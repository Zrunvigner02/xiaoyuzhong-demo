Param(
  [string]$Lang = "ace_Arab",
  [int]$Workers = 2,
  [string]$RedisUrl = "redis://127.0.0.1:6379"
)

Write-Host "Starting $Workers scrapy workers for lang=$Lang with REDIS_URL=$RedisUrl"
for ($i=1; $i -le $Workers; $i++) {
  Write-Host "Starting worker $i"
  Start-Process -NoNewWindow -FilePath powershell -ArgumentList "-NoProfile -Command \"$env:REDIS_URL='$RedisUrl'; scrapy crawl multilang -a lang=$Lang\""
}

Write-Host "Workers started. Use Get-Process or check logs to monitor."
