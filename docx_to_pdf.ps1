# Convert .docx files to PDF next to each file using Microsoft Word.
# Usage: powershell -File docx_to_pdf.ps1 file1.docx [file2.docx ...]
$word = New-Object -ComObject Word.Application
$word.Visible = $false
$word.DisplayAlerts = 0
try {
    foreach ($f in $args) {
        $in = (Resolve-Path -LiteralPath $f).Path
        $out = [System.IO.Path]::ChangeExtension($in, ".pdf")
        $doc = $word.Documents.Open($in, $false, $true)
        $doc.SaveAs2($out, 17)   # 17 = wdFormatPDF
        $doc.Close($false)
        Write-Output $out
    }
}
finally {
    $word.Quit()
}
