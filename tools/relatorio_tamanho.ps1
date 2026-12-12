# Relatório de tamanho do pacote (auditoria de otimização): quanto pesa cada pasta e cada arquivo grande de dist\ArquivoLocal.
param([string]$Pasta = 'dist\ArquivoLocal')
$ErrorActionPreference = 'Continue'
$raiz = (Resolve-Path $Pasta).Path
function MB($b) { '{0,8:N1} MB' -f ($b / 1MB) }
function Tamanho($caminho) { (Get-ChildItem -LiteralPath $caminho -Recurse -File -Force -ErrorAction SilentlyContinue | Measure-Object Length -Sum).Sum }
"== TAMANHO TOTAL =="
MB (Tamanho $raiz)
Get-ChildItem dist -File -ErrorAction SilentlyContinue | ForEach-Object { '{0}  {1}' -f (MB $_.Length), $_.Name }
foreach ($nivel in @($raiz, (Join-Path $raiz '_internal'))) {
  if (-not (Test-Path $nivel)) { continue }
  "`n== PASTAS EM $($nivel.Substring($raiz.Length)) =="
  Get-ChildItem -LiteralPath $nivel -Directory | ForEach-Object { [pscustomobject]@{ B = (Tamanho $_.FullName); N = $_.Name } } |
    Sort-Object B -Descending | Select-Object -First 25 | ForEach-Object { '{0}  {1}' -f (MB $_.B), $_.N }
}
"`n== PASTAS DENTRO DE PySide6 =="
$qt = Join-Path $raiz '_internal\PySide6'
if (Test-Path $qt) {
  Get-ChildItem -LiteralPath $qt -Directory | ForEach-Object { [pscustomobject]@{ B = (Tamanho $_.FullName); N = $_.Name } } | Sort-Object B -Descending | ForEach-Object { '{0}  {1}' -f (MB $_.B), $_.N }
  "-- DLLs e módulos do Qt acima de 1 MB --"
  Get-ChildItem -LiteralPath $qt -File | Where-Object Length -gt 1MB | Sort-Object Length -Descending | ForEach-Object { '{0}  {1}' -f (MB $_.Length), $_.Name }
}
"`n== 40 MAIORES ARQUIVOS =="
Get-ChildItem -LiteralPath $raiz -Recurse -File -Force | Sort-Object Length -Descending | Select-Object -First 40 |
  ForEach-Object { '{0}  {1}' -f (MB $_.Length), $_.FullName.Substring($raiz.Length) }
"`n== POR EXTENSÃO =="
Get-ChildItem -LiteralPath $raiz -Recurse -File -Force | Group-Object Extension | ForEach-Object { [pscustomobject]@{ B = ($_.Group | Measure-Object Length -Sum).Sum; N = $_.Name; C = $_.Count } } |
  Sort-Object B -Descending | Select-Object -First 12 | ForEach-Object { '{0}  {1} ({2} arquivos)' -f (MB $_.B), $_.N, $_.C }
