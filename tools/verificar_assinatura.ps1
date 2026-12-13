# Confere a assinatura digital (Authenticode) de arquivos do Windows: powershell -File tools\verificar_assinatura.ps1 dist\Arquivo-Local-1.1.0-Setup.exe
# Sai com erro se algum arquivo não estiver «Valid». Mostra quem assinou, para você comparar com o editor esperado.
param([Parameter(Mandatory = $true, ValueFromRemainingArguments = $true)][string[]]$Arquivos)
$falhou = $false
foreach ($arquivo in $Arquivos) {
    $assinatura = Get-AuthenticodeSignature -FilePath $arquivo
    $assinante = if ($assinatura.SignerCertificate) { $assinatura.SignerCertificate.Subject } else { '(sem assinatura)' }
    Write-Host ("{0}: {1} — {2}" -f $arquivo, $assinatura.Status, $assinante)
    if ($assinatura.Status -ne 'Valid') { $falhou = $true }
}
if ($falhou) { exit 1 }
