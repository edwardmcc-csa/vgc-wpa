$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null=[Windows.Graphics.Imaging.BitmapDecoder,Windows.Graphics.Imaging,ContentType=WindowsRuntime]
$null=[Windows.Media.Ocr.OcrEngine,Windows.Foundation,ContentType=WindowsRuntime]
$asTask=[System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {$_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetGenericArguments().Count -eq 1} | Select-Object -First 1
function Wait-WinOperation($operation,[type]$type){
 $task=$asTask.MakeGenericMethod($type).Invoke($null,@($operation))
 $task.GetAwaiter().GetResult()
}
$ocr=[Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()

if (!$ocr) { throw 'Install a Windows OCR language pack.' }
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
while ($null -ne ($encoded = [Console]::ReadLine())) {
    $frame = [Windows.Storage.Streams.InMemoryRandomAccessStream,Windows.Storage.Streams,ContentType=WindowsRuntime]::new()
    try {
        $stream = [System.IO.WindowsRuntimeStreamExtensions]::AsStreamForWrite($frame)
        $bytes = [Convert]::FromBase64String($encoded)
        $stream.Write($bytes, 0, $bytes.Length)
        $stream.Flush()
        $frame.Seek(0)
        $decoder = Wait-WinOperation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($frame)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Wait-WinOperation ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        try {
            $result = Wait-WinOperation ($ocr.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
            $lines = foreach ($line in $result.Lines) {
                if ($line.Words[0].BoundingRect.X -lt 1000) { $line.Text }
            }
            [Console]::WriteLine(($lines -join ' | '))
        } finally { $bitmap.Dispose() }
    } finally { $frame.Dispose() }
}
