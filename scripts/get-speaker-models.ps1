# Downloads the two speaker models (about 32 MB) into models\speaker. Without them the app still
# transcribes and analyses every clip; it only leaves out who spoke.
# Run: powershell -ExecutionPolicy Bypass -File scripts\get-speaker-models.ps1
# "speaker-recongition-models" is the real release tag on GitHub, misspelled there; do not correct it.

$dir = "models\speaker"
$base = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
New-Item -ItemType Directory -Force $dir | Out-Null
curl.exe -L -o "$dir\segmentation.tar.bz2" "$base/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
tar -xjf "$dir\segmentation.tar.bz2" -C $dir
Remove-Item "$dir\segmentation.tar.bz2"
curl.exe -L -o "$dir\wespeaker_en_voxceleb_resnet34_LM.onnx" "$base/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx"
