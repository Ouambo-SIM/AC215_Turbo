// The upload window: choosing a file, checking it, and starting the evaluation.

// ---------------------------------------------------------------- upload modal
const modal = $("uploadModal"), dropzone = $("dropzone"), fileInput = $("fileInput");
const submitBtn = $("submitUploadBtn"), feedback = $("validationFeedback");
let selectedFile = null;

function openModal() {
    if (!requireConnection()) return;
    const canUpload = !!state.user?.can_upload_models;
    $("uploadSection").classList.toggle("hidden", !canUpload);
    $("uploadRestricted").classList.toggle("hidden", canUpload);
    submitBtn.classList.toggle("hidden", !canUpload);
    modal.classList.add("active");
    resetUploadForm();
}
function closeModal() { modal.classList.remove("active"); }
$("openUploadModalBtn").addEventListener("click", openModal);
$("emptyUploadBtn").addEventListener("click", openModal);
$("closeUploadModalBtn").addEventListener("click", closeModal);
$("cancelUploadBtn").addEventListener("click", closeModal);
modal.addEventListener("click", (e) => { if (e.target === modal) closeModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") { closeModal(); closeDbModal(); } });

dropzone.addEventListener("click", () => fileInput.click());
dropzone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); } });
dropzone.addEventListener("dragover", (e) => { e.preventDefault(); dropzone.classList.add("dragover"); });
dropzone.addEventListener("dragleave", () => dropzone.classList.remove("dragover"));
dropzone.addEventListener("drop", (e) => {
    e.preventDefault(); dropzone.classList.remove("dragover");
    if (e.dataTransfer.files.length) handleFileSelection(e.dataTransfer.files[0]);
});
fileInput.addEventListener("change", (e) => { if (e.target.files.length) handleFileSelection(e.target.files[0]); });

function handleFileSelection(file) {
    selectedFile = file;
    const ext = file.name.substring(file.name.lastIndexOf(".")).toLowerCase();
    feedback.style.display = "block";
    if (![".joblib", ".pkl"].includes(ext)) {
        feedback.className = "validation-feedback-box feedback-error";
        feedback.innerHTML = `❌ <strong>Invalid format:</strong> "${esc(file.name)}". Only .joblib and .pkl models are accepted.`;
        submitBtn.disabled = true;
    } else if (file.size > 150 * 1024 * 1024) {
        feedback.className = "validation-feedback-box feedback-error";
        feedback.innerHTML = "❌ <strong>Too large:</strong> the file is over 150MB.";
        submitBtn.disabled = true;
    } else {
        feedback.className = "validation-feedback-box feedback-success";
        feedback.innerHTML = `✓ <strong>Ready:</strong> "${esc(file.name)}" (${(file.size / (1024 * 1024)).toFixed(2)} MB).`;
        submitBtn.disabled = false;
    }
}
submitBtn.addEventListener("click", () => {
    if (!selectedFile) return;
    const file = selectedFile;
    closeModal();
    runEvaluation({ file });
});
$("useDemoBtn").addEventListener("click", () => { closeModal(); runEvaluation({ demo: true }); });
function resetUploadForm() {
    selectedFile = null; fileInput.value = ""; submitBtn.disabled = true;
    feedback.style.display = "none"; feedback.innerHTML = "";
}
