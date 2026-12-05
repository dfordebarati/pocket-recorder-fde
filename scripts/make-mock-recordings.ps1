# Builds spoken mock meetings with Windows text to speech (16 kHz, 16-bit, mono, like the contract),
# plus a manifest.json in the brief's shape, so the app can be tested without recording real people.
# Run: powershell -ExecutionPolicy Bypass -File scripts\make-mock-recordings.ps1

param([string]$OutDir = "data\mock-recordings")

Add-Type -AssemblyName System.Speech
New-Item -ItemType Directory -Force $OutDir | Out-Null
$format = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo(16000,
    [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
$voices = @{ F = "Microsoft Zira Desktop"; M = "Microsoft David Desktop"; G = "Microsoft Hazel Desktop" }

function New-MockRecording([string]$File, [object[]]$Lines) {
    $prompt = New-Object System.Speech.Synthesis.PromptBuilder
    foreach ($line in $Lines) {
        $prompt.StartVoice($voices[$line[0]])
        $prompt.AppendText($line[1])
        $prompt.EndVoice()
        $prompt.AppendBreak([TimeSpan]::FromMilliseconds(500))
    }
    $synth = New-Object System.Speech.Synthesis.SpeechSynthesizer
    $synth.SetOutputToWaveFile((Join-Path (Resolve-Path $OutDir) $File), $format)
    $synth.Speak($prompt)
    $synth.Dispose()
}

New-MockRecording "rec_01_vendor_call.wav" @(
    @("F", "Hi Ravi, thanks for joining. Let's go over the packaging order for the pilot."),
    @("M", "Sure, Ananya. We can deliver two thousand boxes, but we need the purchase order first."),
    @("F", "Understood. I will send the purchase order by Thursday, and I will confirm the delivery address by Friday."),
    @("M", "Great. Our price is forty two rupees per box, and that price holds until the fifteenth of December."),
    @("F", "Okay. Let's have a follow up call next Tuesday at three p m to lock the delivery date."),
    @("M", "Works for me. I will email you the updated quote today.")
)
New-MockRecording "rec_02_team_standup.wav" @(
    @("F", "Morning everyone, quick stand up."),
    @("M", "Yesterday I fixed the upload bug. Today I am finishing dashboard search, and it should be ready by tomorrow evening."),
    @("G", "I am preparing the investor deck. Ananya, I need the revenue numbers from you by Friday."),
    @("F", "I will share the numbers on Thursday. The investor demo is on December tenth at eleven a m, so let's do a dry run on the ninth."),
    @("M", "One blocker. The staging server is down, so I will ask Rahul to restart it this morning.")
)
New-MockRecording "rec_03_hiring_sync.wav" @(
    @("M", "We have three candidates left for the backend role."),
    @("F", "Good. Let's schedule the final interviews for Monday the seventh."),
    @("M", "I will send the calendar invites today and share the take home results by Saturday."),
    @("F", "Please also draft the offer letter template, Kabir. We want to close the role this month.")
)
# The leading comma keeps a one-line script as a list of lines; PowerShell would flatten it otherwise.
New-MockRecording "clip.wav" @(
    , @("F", "Note to self. Call the bank on Monday about the loan papers, and ask Priya for the signed lease.")
)

$manifest = @(
    [ordered]@{ file = "rec_01_vendor_call.wav"; device_id = "rec-demo"; recorded_at = "2026-12-01T10:05:00+05:30" },
    [ordered]@{ file = "rec_02_team_standup.wav"; device_id = "rec-demo"; recorded_at = "2026-12-02T09:30:00+05:30" },
    [ordered]@{ file = "rec_03_hiring_sync.wav"; device_id = "rec-demo"; recorded_at = "2026-12-03T16:00:00+05:30" }
)
ConvertTo-Json $manifest | Set-Content -Encoding utf8 (Join-Path $OutDir "manifest.json")
Get-ChildItem $OutDir | ForEach-Object { "{0}  {1:N0} KB" -f $_.Name, ($_.Length / 1KB) }
