
import numpy as np

from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.compose import ColumnTransformer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import (
    StandardScaler,
    OneHotEncoder,
    OrdinalEncoder
)

class CyclicalEncoder(BaseEstimator, TransformerMixin):
    def __init__(self, max_value):
        self.max_value = max_value

    def fit(self, X, y=None):

        if hasattr( X, "columns"):
            self.feature_names_in_= list(X.columns)
        else:
            self.feature_names_in_= [f"x{i}" for i in range(X.shape[1])]

        self.feature_names_out_= []
        for f in self.feature_names_in_:
            self.feature_names_out_.extend([f"{f}_sin", f"{f}_cos"])
        
        return self

    def transform(self, X):
        X = np.asarray(X)
        sin_x = np.sin(2 * np.pi * X / self.max_value)
        cos_x = np.cos(2 * np.pi * X / self.max_value)

        return np.c_[sin_x, cos_x]

    def get_feature_names_out(self, input_features= None):

        return np.array(self.feature_names_out_)
    
def preprocessor_builder( lags=None, cat_ftrs= None, ordinal_ftrs= None, ordinal_cats=None, target_ftr_tolag=None, month_ftrs=None, wday_ftrs= None): 

   

    my_preprocessor = ColumnTransformer(
            transformers=[
                ('month_enc', Pipeline([
                          ('cyc1',CyclicalEncoder(max_value=12)),
                           ('scale1', StandardScaler())
                ]), month_ftrs),
                ('wday_enc',  Pipeline([
                          ('cyc2', CyclicalEncoder(max_value=7)),
                          ('scale2', StandardScaler())
                
                ]),wday_ftrs),
                ('onehot',  Pipeline([ 
                                     ('oh',OneHotEncoder(sparse_output=False,handle_unknown='ignore')),
                                       ('scale3', StandardScaler())
                                     ]), cat_ftrs),
                ('ord', Pipeline([('orde', OrdinalEncoder(categories=ordinal_cats, handle_unknown="use_encoded_value", unknown_value=-1)),
                                  ('scale4', StandardScaler())
                                 ]), ordinal_ftrs),

            
            ])

    return my_preprocessor