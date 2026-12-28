# PayPulse 高併發實驗手冊

目標是驗證同時核准請款時，每筆資金移動是否正確，並找出增加並行數後的延遲變化。程式直接呼叫 Django Transaction.execute，不對外發 HTTP 請求。可在 Windows 的 WSL2、Linux x86-64 或 Azure Linux VM 以一般使用者執行。只用臨時 PostgreSQL，不讀寫原始帳戶，不需要 Azure 訂閱 ID。

## 執行與留存

在含本目錄的專案根目錄執行。使用 Python 3.12，確保 /tmp 可寫、允許 loopback TCP 並能同時啟動至少 125 個 PostgreSQL 連線。不要以 root 執行。

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r experiments/requirements.txt
python manage.py test payapp
mkdir -p lab-output
run=lab-output/$(date -u +%Y%m%dT%H%M%SZ)
python -m experiments.run --smoke --repeat 1 --output "$run-smoke.jsonl" &&
python -m experiments.report "$run-smoke.jsonl" &&
python -m experiments.run --repeat 3 --output "$run.jsonl" &&
python -m experiments.report "$run.jsonl" > "$run.md"
```

快速模式只用 1、4 個 worker，每組 8 次，驗證環境即可。完整模式每組 100 次，預設跑三輪。每次執行建立新資料庫，離開時關閉並移除。程式拒絕覆寫現有檔案。可用下列 Docker 指令替代 Python 安裝，容器只需要 loopback。失敗時保留 JSONL 的最後一行。

```bash
docker build -f experiments/Dockerfile -t paypulse-lab .
mkdir -p lab-output
run=lab-output/docker-$(date -u +%Y%m%dT%H%M%SZ)
docker run --rm --network none --cpus=2 --memory=4g paypulse-lab > "$run.jsonl" &&
python3 -m experiments.report "$run.jsonl" > "$run.md"
```

## 測項與判定

每一組建立全新帳戶與請款。除下表另述外，每戶起始 £200，每筆 £1，均為不同請款。每輪有 12 組，偶數輪反轉順序以減少順序效應。先執行原有 11 項回歸測試，涵蓋入帳失敗回滾、授權、非法金額、匯率和餘額邊界。

|測項|並行數|操作與要驗證的風險|每輪每組必須得到的結果|
|---|---|---|---|
|spread 分散帳戶|1、8、32、100|每個 worker 使用自己的付款與收款帳戶，建立對照組|100 筆成功，每戶依分配筆數精確增減|
|hot 熱門帳戶|1、8、32、100|所有 worker 共用同一對帳戶，觀察同列競爭|100 筆成功，餘額 £100、£300|
|overdraw 超額競爭|100|雙方起始各 £50，同時競爭有限餘額|50 筆成功、50 筆拒絕，剩 £0、£100|
|replay 重送|100|100 個 worker 核准相同請款 ID|1 筆成功、99 次拒絕，剩 £199、£201|
|reverse 雙向|100|A→B 與 B→A 各 50 筆，觀察相反方向鎖定|100 筆成功，無死鎖，各 £200|
|fx 跨幣別|100|£1.02 × 1.25，每筆 1.275 美元進位至 1.28|100 筆成功，餘額 £98、$328|

每組核對回應分布、成功 ID 集合與筆數、請款總列數、逐戶期末餘額和非負餘額。任一不符、資料庫例外或逾時均視為失敗，不做自動重試。鎖等待上限 10 秒、單一 SQL 15 秒、集合等待 45 秒。失敗先比對 outcomes 與 checks，再檢查 SQLSTATE、程序上限與記憶體。未收齊所有組別時報表拒絕產生通過結果。

## 量測方法與限制

- 先建立各自的連線，再由 barrier 同步放行。每個 worker 依序處理自己的任務。這是封閉式短批次，100 worker 代表 100 個已就緒的用戶端，無法保證同一瞬間有 100 個 SQL 在執行。
- 計時從放行至最後一次返回。attempts_s 包含拒絕，commits_s 只計成功入帳。分位數對每組全部嘗試取 nearest rank，再取各輪中位數。重送組的高嘗試率不能當付款吞吐量。100 筆的 p99 容易受單筆波動影響。
- 正確性零容忍。性能暫作觀察，未設定業務 SLA。相同硬體和版本若 p95 上升超過 20% 或入帳率下降超過 15%，建議重跑五輪並比對 CPU、磁碟等待和鎖等待。這兩個比例是調查門檻。
- 不含登入、CSRF、HTTP、連線建立、直接轉帳重送、故障切換或長時間穩態容量。Python 與 DB 共用主機，不能只憑延遲認定資料庫是瓶頸。

## Azure 重跑設計

|選擇|如何配置|適合回答的問題|
|---|---|---|
|Linux VM，建議先做|固定同一台 x86-64 VM，記錄 SKU、磁碟級別與區域。使用上面的 Docker 指令。同步以 vmstat 1 記錄主機資訊|資源固定後，熱門帳戶相對分散帳戶的代價是多少？|
|Container Apps 手動 Job|使用同一映像，單一 replica、parallelism 1、重試 0、逾時 900 秒，建議 2 vCPU、4 GiB。保留單次執行的容器 stdout 純 JSON 行，依原順序匯出後交給 report.py|同一程式在受管環境能否重現對帳結果？|

容器內的臨時 PostgreSQL 僅適用於此實驗。不要將多個各自有臨時 DB 的副本視為同一支付服務。要比較 HTTP 伸縮，下一階段改成獨立流量產生器、共享 PostgreSQL 與同一套應用映像。先固定 1 replica，再測 1–4 replicas。分開記錄 5 分鐘預熱、每階 10 分鐘的 10/25/50 RPS、60 秒雙倍突波、30 分鐘穩態及 5 分鐘恢復。任何對帳差異立即停測。這一階段尚未實作。

## 每次實驗的附註

保存 Git SHA、UTC、平台、區域、SKU、CPU/RAM 限制、磁碟、映像 digest、實際資源使用率、JSONL、Markdown、異常與重跑理由。只公開去識別化結果。測後確認 Job 已結束，VM 已解除配置，另檢查磁碟、映像與日誌保留。

[本機結果](results.md) · [原始紀錄](local.jsonl) · [Azure Jobs](https://learn.microsoft.com/azure/container-apps/jobs) · [Azure VM](https://learn.microsoft.com/azure/virtual-machines/sizes/general-purpose/dsv5-series)
