
import numpy as np
import pandas as pd

from sklearn.base import clone
from sklearn.pipeline import Pipeline
from sklearn.model_selection import (
    GridSearchCV,
    ParameterGrid,
    TimeSeriesSplit,
    train_test_split,
)
from sklearn.metrics import mean_squared_error
from sklearn.linear_model import Lasso, Ridge
from sklearn.ensemble import RandomForestRegressor
from xgboost import XGBRegressor
from IPython.display import display  # to replace


from io import BytesIO
from google.cloud import storage


import wandb
import joblib
import json

from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator, ValidationError, model_validator
import os



def GridSearchCV_XGB_early_stopping_Regression( estimator, param_grid, 
                                               cv, verbose, X, y, model, preprocessor,
                                               scoring= mean_squared_error, return_results=False):
   
    """
    Perform manual grid search with cross-validation for an XGBoost regressor
    using early stopping and RMSE evaluation.
    
    This function evaluates all parameter combinations in `param_grid` using
    cross-validation. For each fold, the data are preprocessed, an XGBoost
    regression model is trained with early stopping on the validation set,
    and performance is measured using the root mean squared error (RMSE).
    The parameter set achieving the lowest mean validation RMSE is selected.
    
    Parameters
    ----------
    estimator : object
        Placeholder argument (not used). Included for API consistency.
    param_grid : dict
        Dictionary with parameter names as keys and lists of parameter
        settings to try, as in sklearn's `ParameterGrid`.
    cv : sklearn.model_selection.BaseCrossValidator
        Cross-validation splitting strategy (e.g., KFold, TimeSeriesSplit).
    verbose : bool or int
        Verbosity level passed to the model's `fit` method.
    X : pandas.DataFrame
        Feature matrix.
    y : array-like
        Target vector.
    model : xgboost.XGBRegressor
        XGBoost regressor instance to be trained and tuned.
    preprocessor : sklearn transformer
        Preprocessing transformer applied to the features before model fitting.
    scoring : callable, default=mean_squared_error
        Scoring function used to evaluate predictions. Must be
        `sklearn.metrics.mean_squared_error`; RMSE is computed internally.

    Returns
    -------
    best_parameter : dict
        Parameter set from `param_grid` that yields the lowest mean
        validation RMSE across folds.
    corr_train_score : float
        Mean training RMSE corresponding to the best parameter set.

    Raises
    ------
    ValueError
        If `scoring` is not `mean_squared_error`.

    Notes
    -----
    - Early stopping is applied with `early_stopping_rounds=50` using the
      validation fold as the evaluation set.
    - RMSE is computed as the square root of the mean squared error.
    - This function does not refit the model on the full dataset after
      selecting the best parameters.

    Examples
    --------
    >>> best_params, train_rmse = GridSearchCV_XGB_early_stopping_Regression(
          estimator=None,
          param_grid=param_grid,
          cv=tscv,
          verbose=False,
          X=X,
          y=y,
          model=xgb_model,
          preprocessor=preprocessor
      )
    """
    if scoring!= mean_squared_error:
        raise ValueError(" This function was made for regression with sqrt mean squared error for scoring. consider modifying the function")

    if not isinstance(param_grid, dict) or len(param_grid) == 0:
        raise TypeError("param_grid must be a non-empty dictionary.")

    if not hasattr(cv, "split"):
        raise TypeError("cv must be a valid cross-validation splitter with a split() method.")

    if not isinstance(X, pd.DataFrame):
        raise TypeError("X must be a pandas DataFrame (this function uses .iloc indexing).")

    if X.shape[0] != len(y):
        raise ValueError("X and y must have the same number of rows.")

    if not hasattr(preprocessor, "fit") or not hasattr(preprocessor, "transform"):
        raise TypeError("preprocessor must implement fit() and transform().")
  
    mean_val_scores=np.zeros(len(ParameterGrid(param_grid)))
    mean_train_scores=np.zeros(len(ParameterGrid(param_grid)))
    cv_results = []
    prep = Pipeline(steps=[('preprocessor', preprocessor)])
                              
    for p in range(len(ParameterGrid(param_grid))):
            params= ParameterGrid(param_grid)[p]

            splits_train_sc= np.zeros(len(list(cv.split(X))))
            splits_val_sc= np.zeros(len(list(cv.split(X))))

    
            for sp, (train_index, val_index) in enumerate(cv.split(X)):
                  X_train= X.iloc[train_index]
                  y_train= y[train_index]
                  X_val= X.iloc[val_index]
                  y_val= y[val_index]

                  this_prep = clone(prep)
                  this_model= clone(model)
                  
                  
                  X_train_t= this_prep.fit_transform(X_train)
                  X_val_t   = this_prep.transform(X_val)
                
                  this_model.set_params(**params,early_stopping_rounds=50)
                  
                  this_model.fit(X_train_t, y_train, eval_set=[(X_val_t, y_val)], verbose= verbose)
        
                  y_train_pred= this_model.predict(X_train_t)
                  y_val_pred= this_model.predict(X_val_t)

                  splits_train_sc[sp]=  np.sqrt(scoring(y_train, y_train_pred))
                  splits_val_sc[sp]=   np.sqrt(scoring(y_val, y_val_pred))

                  
             
             
            mean_train_scores[p]= splits_train_sc.mean()
        
            mean_val_scores[p]= splits_val_sc.mean()

            cv_results.append({
                     "params": params,
                    "mean_train_rmse": float(splits_train_sc.mean()),
                    "mean_val_rmse": float(splits_val_sc.mean()),
                    "train_rmse_per_fold": splits_train_sc.tolist(),
                    "val_rmse_per_fold": splits_val_sc.tolist()
                    })
        
    best_parameter= ParameterGrid(param_grid)[np.argmin(mean_val_scores)]
    best_val_score= mean_val_scores.min()
    corr_train_score= mean_train_scores[np.argmin(mean_val_scores)]

    if return_results:
        return best_parameter, corr_train_score, best_val_score, cv_results

    return best_parameter, corr_train_score



def MLpipe_TimeSeriesSplit_RMSE(X, y, preprocessor, ML_algo, param_grid, 
                                XGBoost= False, tiseries_n_splits=None, return_results=False):
    """
    Run a time-series machine learning pipeline with preprocessing,
    hyperparameter tuning, and RMSE evaluation.

    This function performs a single chronological train/test split
    (80% / 20%, without shuffling), followed by hyperparameter tuning
    on the training portion using TimeSeriesSplit cross-validation.
    Model performance is evaluated on the held-out test set using
    root mean squared error (RMSE).

    Two workflows are supported:
    - Standard sklearn models using GridSearchCV.
    - XGBoost regression using a custom grid search with early stopping.

    Parameters
    ----------
    X : pandas.DataFrame or numpy.ndarray
        Feature matrix ordered in time. Must have the same number of rows as `y`.
    y : pandas.Series or numpy.ndarray
        Target vector ordered in time.
    preprocessor : sklearn.compose.ColumnTransformer
        Preprocessing transformer applied before model fitting.
    ML_algo : sklearn estimator
        Machine learning estimator used in the pipeline (e.g., Lasso, Ridge,
        ElasticNet, XGBRegressor).
    param_grid : dict
        Dictionary defining the hyperparameter search space.
    XGBoost : bool, default=False
        If True, uses a custom grid search with early stopping for XGBoost.
        If False, uses sklearn's GridSearchCV.
    tiseries_n_splits : int, optional
        Number of splits for TimeSeriesSplit cross-validation.

    Returns
    -------
    test_score : float
        RMSE of the best model evaluated on the test set.
    best_model : sklearn estimator
        Best fitted model obtained after hyperparameter tuning.

    Raises
    ------
    ValueError
        If the number of rows in X and y do not match, or if preprocessing
        causes row loss.
    TypeError
        If `param_grid` is not a dictionary or if `XGBoost` is not a boolean.

    Notes
    -----
    - The train/test split is chronological (shuffle=False).
    - Hyperparameter selection minimizes RMSE.
    - For non-XGBoost models, GridSearchCV uses
      `neg_root_mean_squared_error` as the scoring metric.
    - For XGBoost models, early stopping is applied during cross-validation
      and disabled when refitting on the full training set.
    - This function fits and returns a single best model (not multiple runs).

    Examples
    --------
    >>> test_rmse, model = MLpipe_TimeSeriesSplit_RMSE(
    ...     X=X,
    ...     y=y,
    ...     preprocessor=preprocessor,
    ...     ML_algo=model,
    ...     param_grid=param_grid,
    ...     XGBoost=False,
    ...     tiseries_n_splits=4
    ... )
    """
    if not isinstance(X, (pd.DataFrame, np.ndarray)):
        raise TypeError("X must be a pandas DataFrame or a NumPy array.")

    if not isinstance(y, (pd.Series, np.ndarray)):
        raise TypeError("y must be a pandas Series or a NumPy array.")

    if not hasattr(preprocessor, "fit") or not hasattr(preprocessor, "transform"):
        raise TypeError("preprocessor must implement fit() and transform().")

    if not hasattr(ML_algo, "fit") or not hasattr(ML_algo, "predict"):
        raise TypeError("ML_algo must implement fit() and predict().")

    if not isinstance(tiseries_n_splits, int) or tiseries_n_splits < 2:
        raise ValueError("tiseries_n_splits must be an integer >= 2.")

    if X.shape[0] != y.shape[0]:
        raise ValueError("row mismatch between inputs X matrix and y matrix")
        
    if not isinstance(param_grid, dict):
        raise TypeError("param_grid should be a dictionary")
        
    if not isinstance(XGBoost, bool):
        raise TypeError("XGBoost should be a Boolean Value specifying if the model is XGBoost")

   
    test_score = None
    best_model = None
    best_params=[]
    cv_results = None
    best_cv_rmse = None

    nr_states= list(range(10))
    
        
    X_other, X_test, y_other, y_test= train_test_split(X, y, 
                                    test_size=0.2, shuffle=False)

        
        
    tscv = TimeSeriesSplit(n_splits= tiseries_n_splits)

        
    pipe = Pipeline([
                  ("preprocess", preprocessor),
                       ("model", ML_algo)
                    ])
 
    grid= GridSearchCV(pipe, param_grid= param_grid, 
                           scoring= 'neg_root_mean_squared_error',
                           cv=tscv, return_train_score = True, verbose=True)

    if XGBoost:
            
           best_parameters, _, best_cv_rmse, cv_results= GridSearchCV_XGB_early_stopping_Regression( estimator=ML_algo, param_grid= param_grid, 
                                                                    cv= tscv, verbose=False, X=X_other, y=y_other, 
                                                                    model= ML_algo, preprocessor=preprocessor,
                                                                    scoring= mean_squared_error, return_results=True)
                                                                                     
           best_parameters_prefixed = {f"model__{k}": v for k, v in best_parameters.items()}
           best_pipe= pipe.set_params(**best_parameters_prefixed, model__early_stopping_rounds=None)
           best_pipe.fit(X_other, y_other)
            
           fitted_preprocessor = best_pipe.named_steps['preprocess']
           X_other_transformed= fitted_preprocessor.transform(X_other)
        
           if  X_other_transformed.shape[0] != X_other.shape[0]:
               raise ValueError("rows lost after preprocessing X_other")

           best_model= best_pipe  #.named_steps['model']
        
           y_test_pred = best_pipe.predict(X_test)
           best_params.append(best_parameters)
           test_score= np.sqrt(mean_squared_error(y_test, y_test_pred))
            
    else:
           grid.fit(X_other, y_other)

           cv_results = pd.DataFrame(grid.cv_results_)

           best_cv_rmse = -grid.best_score_

           print("___________GridSearchCV Complete!! Printing results ____________")
           display(pd.DataFrame(grid.cv_results_))

        
           fitted_preprocessor = grid.best_estimator_.named_steps['preprocess']
           X_other_transformed= fitted_preprocessor.transform(X_other)

        
        
           if  X_other_transformed.shape[0] != X_other.shape[0]:
               raise ValueError("rows lost after preprocessing X_other")
       

           print("\nX_other before transformation:")
           display(X_other.head())


        
           print("\nX_other after transformation:")
           display(pd.DataFrame(X_other_transformed))
        

           best_model= grid.best_estimator_
        
           y_test_pred= best_model.predict(X_test)


           X_test_transformed= fitted_preprocessor.transform(X_test)
        
           if  X_test_transformed.shape[0] != X_test.shape[0]:
                raise ValueError("rows lost after preprocessing X_test")


           print("\nX_test before transformation:")
           display(X_test.head(15))

           print("\nX_test after transformation:")
           display(pd.DataFrame(X_test_transformed).head(15))

           best_params.append(grid.best_params_)
            
           test_score= np.sqrt(mean_squared_error(y_test, y_test_pred))

    if return_results:
        train_predictions = best_model.predict(X_other)

        train_rmse = np.sqrt(
            mean_squared_error(y_other, train_predictions)
        )

        results = {
                "best_params": best_params,
                "train_rmse": float(train_rmse),
                "best_cv_rmse": float(best_cv_rmse),
                "test_rmse": float(test_score),
                "cv_results": cv_results
         }

        return test_score, best_model, results
        
    
    return test_score, best_model


def load_data_from_gcs(bucket_name, file_path, target_column, time_column=None):
    client = storage.Client()

    bucket = client.bucket(bucket_name)
    blob = bucket.blob(file_path)

    data = blob.download_as_bytes()
    df = pd.read_csv(BytesIO(data))

    # Keep observations in chronological order
    if time_column:
        df[time_column] = pd.to_datetime(df[time_column])
        df = df.sort_values(time_column).reset_index(drop=True)

    y = df[target_column]

    columns_to_drop = [target_column]
    if time_column:
        columns_to_drop.append(time_column)

    X = df.drop(columns=columns_to_drop)

    return X, y

def load_json_from_gcs(config_uri):
    if not config_uri.startswith("gs://"):
        raise ValueError("Expected a GCS URI")

    bucket_name, file_path = config_uri[5:].split("/", 1)

    client = storage.Client()
    blob = client.bucket(bucket_name).blob(file_path)

    return json.loads(blob.download_as_text())


# Model and parameter configuration schema the agent should follow
class TrainingConfig(BaseModel):
    model_name: Literal["lasso","ridge", "random_forest", "xgboost"]

    model_params: dict[str, Any] = Field(default_factory=dict)

    param_grid: dict[str, list[Any]]

    cv_splits: int = Field(default=4, ge=2)

    @field_validator("param_grid")
    @classmethod
    def validate_param_grid(cls, value):
        if not value:
            raise ValueError("param_grid cannot be empty")

        for param, values in value.items():
            if not isinstance(values, list) or not values:
                raise ValueError(
                    f"{param} must contain a nonempty list"
                )

            for item in values:
                if (
                    item is not None
                    and (
                        not isinstance(item, (str, int, float, bool))
                        or (
                            isinstance(item, float)
                            and not np.isfinite(item)
                        )
                    )
                ):
                    raise ValueError(
                        f"Unsupported hyperparameter value for {param}"
                    )

        return value



class RunConfig(TrainingConfig):
    data_uri: str
    experiment_id :str | None
    target_column: str
    time_column: str | None = None

    preprocessor_config: dict[str, object]  #prabhdeep should implement a pydantic class to checking this preprocessor config or i can replace dict[str, object] with a dedicated Pydantic model that validates each preprocessing field individually

    output_prefix: str = "training-runs"
    wandb_project: str

    @model_validator(mode="after")
    def validate_run(self):
        if not self.data_uri.startswith("gs://"):
            raise ValueError("data_uri must be a gs:// URI")

        if not self.preprocessor_config:
            raise ValueError("preprocessor_config cannot be empty")

        if not self.target_column:
            raise ValueError("target_column cannot be empty")


        return self
    
def build_model(config: TrainingConfig):

    models = {
        "lasso": Lasso,
        "ridge": Ridge,
        "random_forest": RandomForestRegressor,
        "xgboost": XGBRegressor
    }

    model_class = models[config.model_name]

    model = model_class(**config.model_params)

    return model

# builds from preprocessor_builder() function outside this file
def build_preprocessor(preprocessor_config):

    # Replace this import with  prabhdeep's actual module path.
    from sample_preprocessor import preprocessor_builder

    preprocessor = preprocessor_builder(
        **preprocessor_config
    )

    if not hasattr(preprocessor, "fit") or not hasattr(
        preprocessor, "transform"
    ):
        raise TypeError(
            "preprocessor_builder must return a "
            "sklearn-compatible transformer"
        )

    return preprocessor


# making sure parameter grid keys are valid for a specific model
def validate_model_grid(model, param_grid, is_xgboost=False):

    valid_parameters = model.get_params().keys()

    for parameter in param_grid:

        if is_xgboost:
            # Original custom XGBoost search expects bare names.
            if parameter.startswith("model__"):
                raise ValueError(
                    "Use bare parameter names for XGBoost"
                )
            parameter_name = parameter
        else:
            if not parameter.startswith("model__"):
                raise ValueError(
                    "Use model__ prefix for sklearn GridSearchCV"
                )
            parameter_name = parameter.removeprefix("model__")

        if parameter_name not in valid_parameters:
            raise ValueError(
                f"{parameter_name} is not a valid parameter "
                f"for {type(model).__name__}"
            )


def run_training(
    X,
    y,
    preprocessor,
    ML_algo,
    param_grid,
    bucket_name,
    output_prefix,
    wandb_project,
    XGBoost=False,
    tiseries_n_splits=4,
    experiment_id=None
                            ):
    
    run_id = experiment_id or uuid4().hex

    with wandb.init(
        project=wandb_project,
        id= run_id,
        name=run_id,
        config={
            "algorithm": type(ML_algo).__name__,
            "param_grid": param_grid,
            "cv_splits": tiseries_n_splits,
            "test_size": 0.2
        },
        job_type="training"
                            ) as run:

        # 1. Call your original training function
        test_score, best_model, results = (
            MLpipe_TimeSeriesSplit_RMSE(
                X=X,
                y=y,
                preprocessor=preprocessor,
                ML_algo=ML_algo,
                param_grid=param_grid,
                XGBoost=XGBoost,
                tiseries_n_splits=tiseries_n_splits,
                return_results=True
            )
                    )

        # 2. Record the selected hyperparameters
        run.config.update({
            "best_params": results["best_params"]
        })

        # 3. Record the final training metrics
        run.summary["train_rmse"] = results["train_rmse"]
        run.summary["best_cv_rmse"] = results["best_cv_rmse"]
        run.summary["best_test_rmse"] = results["test_rmse"]
        #run.exeriment_id

        # 4. Record the cross-validation results
        cv_results = results["cv_results"]

        if isinstance(cv_results, pd.DataFrame):
            cv_df = cv_results.copy()
        else:
            cv_df = pd.DataFrame(cv_results)

        # Convert nested objects into strings for the W&B table
        for column in cv_df.columns:
            cv_df[column] = cv_df[column].map(
                lambda value: json.dumps(value, default=str)
                if isinstance(value, (dict, list, np.ndarray))
                else value
            )

        run.log({
            "cross_validation": wandb.Table(dataframe=cv_df)
        })

        # Model upload to gcp is happening here 
        output_path = f"{output_prefix.strip('/')}/{run_id}/model.joblib"  

        with TemporaryDirectory() as temp_dir:
            local_model_path = Path(temp_dir) / "model.joblib"

            # Save the model locally first
            joblib.dump(best_model, local_model_path)

            # Upload to GCS
            client = storage.Client()
            bucket = client.bucket(bucket_name)
            blob = bucket.blob(output_path)

            blob.upload_from_filename(
                str(local_model_path),
                if_generation_match=0
            )

        model_uri = f"gs://{bucket_name}/{output_path}"

        run.summary["model_gcs_uri"] = model_uri

        print("Best model saved to:", model_uri)

        

        return test_score, best_model, results




def main():

    # 1. Get the configuration location
    config_uri = os.environ["TRAINING_CONFIG_URI"]

    # 2. Download and validate the configuration
    config_dict = load_json_from_gcs(config_uri)
    config = RunConfig.model_validate(config_dict)

    print("Training configuration loaded successfully")

    # 3. Load X and y from GCS
    data_uri = config.data_uri
    bucket_name, file_path = data_uri[5:].split("/", 1)

    X, y = load_data_from_gcs(
        bucket_name=bucket_name,
        file_path=file_path,
        target_column=config.target_column,
        time_column=config.time_column
    )

    print("Training data loaded:", X.shape)

    # 4. Build the preprocessor
    preprocessor = build_preprocessor(
        config.preprocessor_config
    )

    # 5. Build the ML algorithm
    ML_algo = build_model(config)

    # 6. Validate model-specific hyperparameters
    is_xgboost = config.model_name == "xgboost"

    validate_model_grid(
        ML_algo,
        config.param_grid,
        is_xgboost=is_xgboost
    )

    # 7. Run training, log metrics, and save model
    test_score, best_model, results = run_training(
        X=X,
        y=y,
        preprocessor=preprocessor,
        ML_algo=ML_algo,
        param_grid=config.param_grid,
        bucket_name=os.environ["TRAINING_BUCKET"],
        output_prefix="training-runs",
        wandb_project="forecasting-monitoring",
        XGBoost=is_xgboost,
        tiseries_n_splits=config.cv_splits,
        experiment_id= config.experiment_id
    )

    print("Training completed")
    print("Best test RMSE:", test_score)

    return results   #############also return wandb id for the agentto retrieve metrics from wandb. 
                                  # also save the trained model in a registry, with run_id so that agent can retrive later for sending to front end and final model registry


if __name__ == "__main__":
    main()


