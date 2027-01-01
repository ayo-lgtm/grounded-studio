# Speak each line of a JSON job to its own WAV with Windows' built-in voices, and record exact word times.
# Text arrives in a file, never on the command line, so nothing in a script can be read as a command.
param([Parameter(Mandatory=$true)][string]$JobPath)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Speech
$job = [IO.File]::ReadAllText($JobPath, [Text.Encoding]::UTF8) | ConvertFrom-Json
foreach ($line in $job.lines) {
  $s = New-Object System.Speech.Synthesis.SpeechSynthesizer
  $s.SelectVoice($job.voice)
  $s.Rate = [int]$job.rate
  # Windows reports word positions at the voice's own sample rate. Recording at any other rate stretches every time.
  $own = $s.Voice.SupportedAudioFormats | Select-Object -First 1
  $hz = if ($own) { $own.SamplesPerSecond } else { 16000 }
  $fmt = New-Object System.Speech.AudioFormat.SpeechAudioFormatInfo($hz, [System.Speech.AudioFormat.AudioBitsPerSample]::Sixteen, [System.Speech.AudioFormat.AudioChannel]::Mono)
  $id = 'sp' + [Guid]::NewGuid().ToString('N')
  Register-ObjectEvent -InputObject $s -EventName SpeakProgress -SourceIdentifier $id | Out-Null
  $s.SetOutputToWaveFile($line.wav, $fmt)
  $s.Speak([string]$line.text)
  $s.SetOutputToNull()
  $marks = @(Get-Event -SourceIdentifier $id -ErrorAction SilentlyContinue | ForEach-Object {
    $a = $_.SourceEventArgs
    [pscustomobject]@{ at = $a.AudioPosition.TotalSeconds; pos = $a.CharacterPosition; len = $a.CharacterCount }
  })
  Unregister-Event -SourceIdentifier $id
  Get-Event -SourceIdentifier $id -ErrorAction SilentlyContinue | Remove-Event
  $s.Dispose()
  [IO.File]::WriteAllText($line.marks, (ConvertTo-Json -InputObject $marks -Compress), (New-Object Text.UTF8Encoding($false)))
}
