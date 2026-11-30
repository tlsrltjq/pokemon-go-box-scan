# Local text recognition with the OCR built into Windows (Windows.Media.Ocr). No network access.
# Usage: windows_ocr.ps1 <language> <scale> <image>...
# Prints one JSON object per image, like the Apple Vision helper:
# {"path", "width", "height", "lines": [{"text", "confidence", "box": [x, y, w, h]}], "error"}
# Boxes use pixels of the given image with a top-left origin, even when it is read enlarged
# (<scale> > 1 helps with small text). Windows OCR gives no confidence, so it is null.
param(
    [Parameter(Mandatory = $true)][string]$Language,
    [Parameter(Mandatory = $true)][double]$Scale,
    [Parameter(ValueFromRemainingArguments = $true)][string[]]$Images
)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding $false

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Storage.StorageFile, Windows.Foundation, ContentType = WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Foundation, ContentType = WindowsRuntime]

$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1

function Wait-Operation($operation, [Type]$type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $null = $task.Wait(-1)
    $task.Result
}

function Write-Result($object) {
    [Console]::Out.WriteLine(($object | ConvertTo-Json -Compress -Depth 6))
}

$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage([Windows.Globalization.Language]::new($Language))
if ($null -eq $engine) {
    [Console]::Error.WriteLine("Windows OCR language not installed: $Language")
    exit 3
}

foreach ($path in $Images) {
    $stream = $null
    try {
        $file = Wait-Operation ([Windows.Storage.StorageFile]::GetFileFromPathAsync((Resolve-Path -LiteralPath $path).ProviderPath)) ([Windows.Storage.StorageFile])
        $stream = Wait-Operation ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
        $decoder = Wait-Operation ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    } catch {
        Write-Result ([ordered]@{ path = $path; lines = @(); error = 'unreadable image' })
        if ($stream) { $stream.Dispose() }
        continue
    }
    $width = [int]$decoder.PixelWidth
    $height = [int]$decoder.PixelHeight
    $factor = [Math]::Min($Scale, [Windows.Media.Ocr.OcrEngine]::MaxImageDimension / [Math]::Max($width, $height))
    $transform = [Windows.Graphics.Imaging.BitmapTransform]::new()
    $transform.ScaledWidth = [uint32][Math]::Round($width * $factor)
    $transform.ScaledHeight = [uint32][Math]::Round($height * $factor)
    $transform.InterpolationMode = [Windows.Graphics.Imaging.BitmapInterpolationMode]::Fant
    $bitmap = Wait-Operation ($decoder.GetSoftwareBitmapAsync(
            [Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,
            [Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied,
            $transform,
            [Windows.Graphics.Imaging.ExifOrientationMode]::IgnoreExifOrientation,
            [Windows.Graphics.Imaging.ColorManagementMode]::DoNotColorManage)) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $result = Wait-Operation ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
    $lines = New-Object System.Collections.ArrayList
    foreach ($line in $result.Lines) {
        $left = [double]::MaxValue; $top = [double]::MaxValue; $right = 0.0; $bottom = 0.0
        $words = New-Object System.Collections.ArrayList
        foreach ($word in $line.Words) {
            $r = $word.BoundingRect
            $left = [Math]::Min($left, $r.X); $top = [Math]::Min($top, $r.Y)
            $right = [Math]::Max($right, $r.X + $r.Width); $bottom = [Math]::Max($bottom, $r.Y + $r.Height)
            $null = $words.Add([ordered]@{
                    text = $word.Text
                    box  = @([Math]::Round($r.X / $factor, 1), [Math]::Round($r.Y / $factor, 1),
                        [Math]::Round($r.Width / $factor, 1), [Math]::Round($r.Height / $factor, 1))
                })
        }
        $null = $lines.Add([ordered]@{
                text       = $line.Text
                confidence = $null
                box        = @([Math]::Round($left / $factor, 1), [Math]::Round($top / $factor, 1),
                    [Math]::Round(($right - $left) / $factor, 1), [Math]::Round(($bottom - $top) / $factor, 1))
                words      = $words
            })
    }
    $bitmap.Dispose()
    $stream.Dispose()
    Write-Result ([ordered]@{ path = $path; width = $width; height = $height; lines = $lines })
}
