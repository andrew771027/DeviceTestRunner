# Device Test Runner Roadmap

目前套件與 runtime 為 1.7.8。已實作環境密鑰注入與串流遮罩。見[完成條件](definition_of_done/definition_of_done_v1.7.8.md)。

本文件保留各版本的功能規劃。`Completed` 表示該節記錄的功能已完成；`Planned` 與 `Future` 表示尚未實作。實際發佈條件與驗證結果請見各版本的完成條件文件。

## 專案用途

Device Test Runner 使用設定檔安排裝置測試流程。

各 Lab 可沿用既有腳本與量測工具。Runner 統一安排執行順序並保存結果，負責：

* 載入測試設定
* 執行測試生命週期
* 控制外部 command 或 script
* 管理 stdout、stderr、report 與其他 artifacts
* 驗證測試輸出
* 彙整執行結果
* 支援 recorder 與 scenario 的協作
* 未來延伸至 remote execution 與 controller／worker 架構

裝置操作由 domain script 負責，流程控制由 Runner 負責。

各 Lab 可以保留既有的 Bash、Python、ADB、Fastboot、Appium 或其他測試工具，並由 Device Test Runner 統一管理執行流程與結果。

## 設計原則

### Orchestration over Domain Logic

Device Test Runner 負責流程控制，但不應承擔所有硬體測試細節。

例如：

* Flash script 負責實際執行 Android image flashing
* Power recorder 負責實際量測與輸出資料
* Scenario script 負責操作裝置與產生測試行為
* Parser 負責解析 domain-specific measurement data
* Device Test Runner 負責安排以上元件的執行順序、狀態與 artifacts

### Configuration-Driven

測試流程應透過 YAML 或其他 configuration definition 描述，而不是把每個 test case 寫死在 runner 裡。

### Artifact-First

每次執行都應留下可追蹤的 artifacts，包括：

* stdout
* stderr
* report.json
* metadata
* recorder output
* measurement files
* validation results
* execution summary

### Failure-Aware Lifecycle

即使某個步驟失敗，runner 仍需正確處理：

* teardown
* recorder stop
* process cleanup
* artifact finalization
* failure reporting

### Incremental Evolution

專案先完成單機版 lifecycle orchestration，再逐步加入：

* validation
* retry
* timeout
* recorder lifecycle
* execution summary
* remote worker
* controller／worker
* keyword-driven test definition

## 版本規劃

### v1.0 — Basic YAML Runner

#### 目標

建立最小可執行的 Device Test Runner。

#### 功能範圍

* YAML configuration
* RunnerConfig model
* DeviceTestCase model
* DeviceInfo model
* Workflow definition
* CommandStepExecutor
* subprocess command execution
* StepResult
* DeviceTestRunner orchestration
* 基本 PASSED／FAILED 判定

相關技術：Configuration loading、Data model design、subprocess、orchestration basics、input／output flow。

#### 狀態

Completed

### v1.1 — Naming and Model Refactoring

#### 目標

統一 YAML、Python models、runner 與 tests 之間的命名。

#### 功能範圍

* 調整 model 命名
* 移除容易與 pytest collection 衝突的名稱
* 對齊 configuration schema
* 改善 module responsibilities
* 更新 unit tests
* 更新 integration tests

相關技術：Naming consistency、Refactoring、backward compatibility、test maintenance。

#### 狀態

Completed

### v1.2 — Artifact Management

#### 目標

將測試輸出集中交由 ArtifactManager 管理。

#### 功能範圍

* ArtifactManager
* 建立每次 execution 的 run directory
* 儲存 step stdout
* 儲存 step stderr
* 產生 report.json
* 在 report.json 寫入 metadata
* 彙整 test case、device 與 execution status
* Artifact directory naming convention

#### 輸出範例

```text
artifacts/
└── <test-case-id>_<timestamp>/
    ├── report.json
    ├── metadata.json
    ├── stdout/
    └── stderr/
```

相關技術：Artifact ownership、Output organization、metadata design、serialization、separation of concerns。

#### 狀態

Completed

### v1.3 — Test Lifecycle

#### 目標

從單一 workflow steps 提升為完整的 test lifecycle orchestration。

#### Lifecycle Stages

```text
global_setup
    ↓
setup
    ↓
scenario
    ↓
teardown
    ↓
global_teardown
```

#### 功能範圍

* LifecycleConfig
* LifecycleSteps
* LifecycleStepContent
* stage-based execution
* stage name 寫入 StepResult
* lifecycle status aggregation
* stage execution ordering
* scenario failure handling
* teardown execution foundation
* lifecycle report structure

相關技術：Test lifecycle、stage orchestration、execution ordering、state transitions、status aggregation。

#### 狀態

Completed

### v1.4 — Artifact Validation

#### 目標

在測試完成後，自動驗證必要 artifacts 是否正確產生。

#### 功能範圍

* ArtifactValidator
* ArtifactValidationResult
* YAML-based validation rules
* File existence validation
* Minimum and maximum file size validation
* File extension validation
* Non-empty directory validation
* CSV columns and row count validation
* JSON path and expected value validation
* Validation result aggregation
* Validation failure 影響最終 run status
* Validation results 寫入 result.json

#### Example Validation Rules

```yaml
artifact:
  output_dir: artifacts
  validation:
    rules:
      - name: check_power_file
        type: exists
        path: recorder/power.csv

      - name: check_power_file_size
        type: file_size
        path: recorder/power.csv
        min_size_bytes: 1024
```

#### Expected Report

```json
{
  "validation": {
    "status": "FAILED",
    "results": [
      {
        "name": "check_power_file",
        "type": "exists",
        "path": "recorder/power.csv",
        "passed": true
      },
      {
        "name": "check_power_file_size",
        "type": "file_size",
        "path": "recorder/power.csv",
        "passed": false,
        "message": "File size is below minimum requirement"
      }
    ]
  }
}
```

相關技術：Validation abstraction、policy separation、domain-independent validation、status aggregation、post-execution verification。

#### 狀態

Completed

### v1.5 — Retry Policy

#### 目標

針對可恢復的失敗提供可設定的 retry mechanism。

#### 功能範圍

* RetryPolicy
* maximum attempts
* retry delay
* attempt history 寫入 StepResult
* 每次 attempt 的 stdout／stderr
* final attempt result aggregation
* retry metadata 寫入 result.json
* retry configuration validation
* 未提供 retry config 時預設只執行一次

#### Example Configuration

```yaml
retry:
  max_attempts: 3
  delay_seconds: 5
```

目前所有失敗的 command attempt 都使用相同 retry policy。依 exit code 或 error category 決定是否重試，將在後續版本擴充。

#### Future Error Classification

初期可區分：

* command not found
* timeout
* transient device unavailable
* adb disconnected
* script failure
* validation failure
* non-retryable configuration error

相關技術：Policy objects、attempt tracking、transient failure、error classification、idempotency。

#### 狀態

Completed

### v1.5.1 — Artifact-Aware Retry

#### 目標

讓 artifact validation 成為 step attempt 成功條件的一部分，使 command 成功但輸出 artifact 尚未就緒或內容無效時，仍可依 retry policy 重試該步驟。

#### 功能範圍

* `after_step` 將 artifact validation rule 綁定到指定 step
* `retry_on_failure` 明確控制 artifact failure 是否觸發 retry
* 每次 attempt 在 command 成功後立即執行該 step 的 retry-enabled rules
* command 與綁定的 artifact rules 全部通過，attempt 才算成功
* 每次 attempt 的 validation results 寫入 `StepAttemptResult` 與 `result.json`
* 非 retry-enabled rules 保留在 lifecycle 結束後的 final validation
* artifact retry exhausted 時停止後續 scenario steps，並維持 teardown guarantees

#### Example Configuration

```yaml
retry:
  max_attempts: 3
  delay_seconds: 1

artifact:
  output_dir: artifacts
  validation:
    rules:
      - name: validate_power_csv
        type: csv_content
        path: results/power.csv
        after_step: run_power_test
        retry_on_failure: true
        required_columns:
          - timestamp
          - power
        min_rows: 2
```

#### 狀態

Completed

### v1.5.2 — Failure Classification

#### 目標

將 process 與 artifact failure 轉換為一致、可報告且可供 retry policy 使用的 failure type，提升 device test failure triage 的速度與可追蹤性。

#### 功能範圍

* `FailureClassifier`
* `NONE`、`TIMEOUT`、`DEVICE_OFFLINE`、`PROCESS_ERROR`、`ARTIFACT_MISSING`、`ARTIFACT_INVALID`
* timeout 與常見 device-offline 訊息分類
* process failure 與 artifact failure priority
* failure-type-aware retry decision
* per-attempt failure type 寫入 `StepAttemptResult` 與 `result.json`
* real subprocess integration coverage

#### 狀態

Completed

### v1.5.3 — Selective Retry and Artifact Criticality

#### 目標

讓使用者依 failure type 精確控制 retry，並區分會阻擋測試結果的 required artifact 與僅供診斷的 optional artifact。

#### 功能範圍

* `retry.retry_on` 接受 `timeout`、`device_offline`、`process_error`、`artifact_missing`、`artifact_invalid`
* 未設定 `retry_on` 時不重試；重複值去重，未知值與 `none` 拒絕載入
* artifact rule 的 `required` 預設為 `true`
* optional artifact validation failure 保留於 report，但不影響 attempt 或 run status
* retry cleanup 僅移除 run directory 內的 required targets
* summary 新增 `failed_required_artifact_rules`

#### 狀態

Completed

### v1.6.0 — Cancellation Foundation

#### 目標

在既有 timeout 與 selective retry 上，提供由 Python 呼叫端控制的取消流程及可追蹤結果。

#### Implemented Features

* `CancellationToken`（threading.Event）、可重複 cancel 與 exception helper。
* Runner 在一般 stage／attempt 邊界檢查取消；executor polling 區分 cancellation 與 timeout。
* 直接子程序 terminate，等待兩秒後必要時 kill；保留已讀取輸出。
* 取消不重試；retry delay 以最多 0.1 秒 polling 回應取消。
* Reachable cleanup 使用新的 execution token，所有 artifact rules 仍執行 final validation。
* `cancel_requested`、attempt `timed_out`／`cancelled`、step `cancelled`、`cancelled_steps` 與 `CANCELLED` status。
* 本機完整 suite：153 passed in 39.39s（2026-09-12，Python 3.14）；150 個函式均有 reviewed Given／When／Then。

#### 待完成項目

* v1.6.1：process-group／child cleanup、輸出收尾、retry process cleanup 與 SIGINT。
* v1.6.2：run-level deadline 與 timeout cancellation request。
* v1.6.3：cleanup scope／timeout、取消邊界路由與 partial artifact／report policy。
* `configs/sample.yaml` 全數通過的示範流程。
* Tag、GitHub Release、issue closure 與手動文件 CI 成功執行的驗證。

#### 狀態

Foundation implemented and locally tested; release pending. 不將完整 Timeout and Cancellation guarantees 標記為完成。

詳細證據：[Architecture](architecture/architecture_v1.6.0.md)、[Test Matrix](test_matrix/test_matrix_v1.6.0.md)、[Definition of Done](definition_of_done/definition_of_done_v1.6.0.md)。

### v1.6.1 — Safe Process Termination

#### 目標

補齊 Process Lifecycle／Cleanup，確保取消、timeout 與 retry 不留下仍在執行的程序或無法結束的輸出 reader。

#### 功能範圍

* terminate → grace period → kill，提供 graceful cancellation。
* Process group termination 與 child process cleanup。
* stdout／stderr threads 正常收尾，保留已讀取輸出，避免後代程序持有 pipe 造成無限等待。
* Retry 前確認前一次 attempt 的程序與輸出 reader 已完成清理，才啟動下一次 attempt。
* Ctrl+C／SIGINT 轉為 cancellation request，沿用 runner 取消流程。
* 可選：第二次 Ctrl+C force exit；需明確說明強制離開可能中斷 cleanup 與 report 寫入。

#### Relationship to v1.6.0

v1.6.0 已有直接 `Popen` 程序的 terminate → 固定兩秒等待 → kill，以及正常路徑的 stdout／stderr thread join。本版本擴充到 process group、後代程序與各種結束路徑的收尾保證，不重做 cancellation token。

目前使用 `shell=True, start_new_session=True`，注入 `ProcessTerminator` 管理同群組的後代程序。SIGTERM 後確認整個群組退出，必要時 SIGKILL；每個 reader 的 join 上限為 2 秒。真實 retry 測試在第二次 attempt 開始時檢查前次 parent／child PID。`main.py` 已接上第一次 SIGINT 取消、第二次 KeyboardInterrupt。

#### 驗收重點

* 取消、step timeout 與 retry 後沒有殘留的受管理子程序。
* 拒絕 graceful termination 的程序會在 grace period 後被強制終止。
* stdout／stderr 收尾可完成，下一次 attempt 不與前一次程序重疊。
* 明確定義支援平台的 process-group 與 signal 行為；SIGTERM 接線另行決定範圍。

#### 狀態

Implemented; locally verified. Release pending.

已驗證 timeout／cancel 下的 parent、child、grandchild 清理、忽略 SIGTERM 的後代、reader 結束與 log 落盤。SIGINT 目前是直接呼叫 handler 的單元測試。尚未驗證真實 CLI signal 路徑、Linux CI、脫離群組的後代，以及正常完成後留下背景程序的處理。

Runtime 為 `1.6.1`，套件仍為 `1.6.0`。完整結果與發佈待辦見 [v1.6.1 完成條件](definition_of_done/definition_of_done_v1.6.1.md)。

### v1.6.2 — Run-level Timeout

#### 目標與實作

已新增可省略的 `run_timeout_seconds`、monotonic watchdog、first-reason-wins cancellation 與 TIMED_OUT status。一般 steps 與 retry delay 共用同一 deadline；step timeout 的 TIMEOUT 分類保持不變。Setup timeout 後可執行 teardown 與 global_teardown，報告保留原始 attempt history。

#### 狀態

Implemented; locally tested working tree. Release pending.

Watchdog 在 global_setup 前啟動，到 cleanup 與 final validation 後才停止；cleanup 使用新 token，尚無獨立總預算。真實短 steps 累計 deadline、cleanup 期間逾時與例外後 report 仍缺少驗證。CLI TIMED_OUT 目前回傳 0，需修正與增加 CLI 測試。套件、runtime 與報告版本已同步為 1.6.2；Linux CI 與發佈另行完成。

介面與邊界見 [架構](architecture/architecture_v1.6.2.md)，證據見 [完成條件](definition_of_done/definition_of_done_v1.6.2.md)。v1.6.3 的 cleanup scope／總預算仍是規劃，不能視為本版保證。

### v1.6.3 — Cancellation-aware Cleanup

設定、cleanup scope、逾時、partial artifacts 與報告行為見 [Cancellation-Aware Cleanup](cancellation_aware_cleanup.md)。本節保留版本規劃與驗收範圍。

#### 目標

將 cancellation 後的 cleanup 從現有 best effort 路由提升為明確的 scope、時間限制與 partial artifact／report policy。

#### 功能範圍

* Cancellation 後執行符合 lifecycle 條件的 teardown 與 global_teardown。
* Teardown 獨立 cancellation scope，不直接沿用已取消的一般工作 token。
* Teardown timeout，明確定義每個 step 與整體 cleanup 的時間預算。
* Partial artifact／report policy：保留已完成 attempt 與輸出，說明未完成或未產生 artifact 的判定與報告方式。
* 保留主要取消原因及 cleanup failure／timeout，避免清理結果覆蓋原始原因。

#### Relationship to v1.6.0

v1.6.0 已在進入 setup 後的取消路徑執行 teardown，並對每個 cleanup attempt 建立新 token；cleanup command 也已有一般 step timeout。這些是本版本的基礎，不是全新功能。

目前實作由 CleanupScope 管理獨立 token 與整體 deadline；cleanup attempts 與 retry delay 共用此 token。global_setup 成功即具備 teardown 條件，global_teardown 在 cleanup token 尚未取消時嘗試執行。未預期例外時的 finalization 仍待處理。

目前 run 結束後仍驗證所有 artifact rules，missing required artifacts 可與 CANCELLED 並存。新的 partial policy 應保留診斷證據，明確決定哪些規則執行或標記未完成，不默默將缺失 artifact 改為通過。

#### 驗收重點

* 覆蓋 run 開始前、global_setup 中、global_setup 完成邊界、setup／scenario 中及 retry delay 的取消路由。
* 不將「取消後 teardown」解讀為所有情況無條件執行：尚未取得資源的階段應依 lifecycle contract 決定清理責任。
* 一般 run 已取消或逾時時，cleanup 仍可執行，但受自己的 timeout 限制。
* Cleanup 失敗、超時或 partial artifact 不會遺失原始取消原因；正常受控收尾可寫出 report。

#### 狀態

Implemented；本機驗證與未完成項目見 [完成條件](definition_of_done/definition_of_done_v1.6.3.md)，尚未確認發佈。

#### v1.6.x Scope Alignment

| 項目 | v1.6.0 現況 | 後續版本責任 |
| --- | --- | --- |
| terminate → wait → kill | 已有直接程序、固定兩秒等待 | v1.6.1 補齊程序群組、後代程序及完整收尾 |
| stdout／stderr join | 正常路徑已有，未保證有界完成 | v1.6.1 處理 pipe、reader 及異常路徑 |
| retry cleanup | 已清理 required artifacts；未保證後代程序結束 | v1.6.1 增加 process cleanup 保證 |
| Ctrl+C／SIGINT | CLI 未接線 | v1.6.1 接入 token cancellation |
| run timeout | 尚未實作 | v1.6.2 新增 deadline 與取消原因 |
| 取消後 teardown | 已有部分路由與每次 attempt 的新 token | v1.6.3 定義完整路由與 cleanup scope |
| teardown timeout | 已套用一般 step timeout | v1.6.3 定義 cleanup 整體時間預算 |
| partial report | 已保留 attempt 輸出並做 final validation | v1.6.3 明確制定 partial policy 與 finalization |

三個版本依序擴充 v1.6.0。實作時需對齊 run 與 cleanup 的截止時間，並在報告中區分 step timeout 與 run cancellation。

### v1.7.x — YAML Variables, Environment and Runtime Context

#### 目標

讓 YAML 可重用靜態參數、設定 command environment，並引用 runner 產生的執行資訊，減少 scripts 與 configuration 中重複的路徑及參數。

安排在 v1.6.3 之後、v1.9 Recorder Lifecycle 之前：先穩定 attempt 與 cleanup 的生命週期，再定義 context 的有效範圍；後續 recorder、hooks 與 job model 可共用這套設定能力。

#### 功能範圍

下表涵蓋整體規劃；run／step environment mapping 與 stage／attempt context 尚未實作，實際進度見各版本段落。

| 能力 | 責任 | 解析時機 |
| --- | --- | --- |
| Static Variable Substitution | YAML `variables` 定義固定值並在支援的設定欄位引用 | 載入時驗證定義，run directory 建立後解析 |
| Environment | 引用 host environment，並透過 run／step `environment` 設定傳入 subprocess 的環境 | 每次 run 建立 host environment snapshot；每個 attempt 組合 subprocess environment |
| Runtime Context | 提供 runner 管理的 run、stage、step、attempt 資訊 | 對應 run／stage／attempt 建立後，在使用欄位前解析 |

* 使用獨立 namespaces，例如 `vars`、`env`、`context`，避免同名變數來源不明。
* 定義可替換欄位、缺少變數的錯誤、literal escaping、巢狀引用與循環引用檢查。
* Environment 合併順序：host snapshot → run environment → step environment；runner 保留欄位不可被覆寫。
* Runtime context 為唯讀；初期範圍包含 run ID、run artifact directory、stage、step name、attempt number。
* 不使用任意 Python expression、eval 或 command substitution 作為模板功能。

#### v1.7.0 — Static Variables

##### 目標

集中宣告固定參數，在建立 run directory 後解析支援欄位。

##### 實作範圍

* `variables` 接受 str、int、float、bool，省略為空 mapping。
* 僅支援 `${{ vars.NAME }}` 與 `${{ run.dir }}`，可重複引用。
* 解析全部 lifecycle command／timeout_second 和 validation path。
* 完整引用保留型別；內插轉為字串；timeout 限有限正 int／float。
* 原始 config 不變；錯誤在 subprocess／watchdog 開始前拋出。
* 不支援 literal escaping、遞迴、算術、environment／secret 或任意欄位替換。

##### 狀態

Implemented; local verification and release gaps are recorded in [完成條件](definition_of_done/definition_of_done_v1.7.0.md)。功能與測試依 `194faf3` 及本次工作目錄核對，tag／GitHub Release 尚未確認。

#### v1.7.1 — Environment

##### 已實作範圍

* 每次 run 建立 host snapshot，以 `${{ env.NAME }}` 取得字串。
* device.serial 在 run directory 建立前解析；同一 resolver 在目錄建立後解析 commands／timeouts／validation paths。
* 缺少名稱拋出 VariableResolutionError；空字串視為已定義。數字字串不能當 step timeout。
* 不修改原始 config；沒有隱式 shell escaping 或 secret masking。

##### 狀態與後續範圍

Implemented；[完成條件](definition_of_done/definition_of_done_v1.7.1.md) 與 [測試矩陣](test_matrix/test_matrix_v1.7.1.md) 記錄本機證據及限制，發佈未確認。Run／step environment mapping、合併順序、保留欄位覆寫政策與顯式預設值未實作，屬於後續設計。Executor 每次 execute 複製 live os.environ，並非使用模板 snapshot。

#### v1.7.2 — Runtime Context

##### 已實作範圍

* serial 先解析 vars／env，三個裝置欄位再由 bind_device 驗證並複製一次。
* `${{ device.serial }}`、`${{ device.product }}`、`${{ device.build }}` 可用於命令與驗證路徑。
* 裝置欄位須為非空、無未解析模板的字串；product／build 保持 literal。
* 原始設定保留，沒有裝置探索、context.*、step output 或自動 shell escaping。

##### 狀態與後續範圍

Implemented；見 [測試矩陣](test_matrix/test_matrix_v1.7.2.md) 與 [完成條件](definition_of_done/definition_of_done_v1.7.2.md)。Run ID、stage、step、attempt context 與 environment mapping 為後續規劃，尚未實作。

#### Proposed YAML

以下為後續 environment mapping 與 attempt context 的整合規劃語法，尚未實作；實作前需確認欄位名稱與替換範圍。

```yaml
variables:
  serial: emulator-5566
  test_mode: idle

environment:
  DEVICE_SERIAL: "${{ vars.serial }}"
  LAB_PROFILE: "${{ env.LAB_PROFILE }}"

lifecycle:
  scenario:
    steps:
      - name: measure
        type: command
        command: bash "$DEVICE_TEST_RUNNER_ROOT/scripts/measure.sh"
        timeout_second: 30
        environment:
          TEST_MODE: "${{ vars.test_mode }}"
          ATTEMPT_NUMBER: "${{ context.attempt }}"
          OUTPUT_DIR: "${{ context.run_artifact_dir }}"
```

此片段展示新增設定，其他必要 sections 仍需提供；`measure.sh` 為示意 script。`${{ ... }}` 是提議的 runner template 語法；既有 `$NAME`／`${NAME}` 仍由 shell 展開。

#### Relationship to v1.6.0

目前 ConfigLoader 建立 models 並保留模板，Runner 使用 StaticVariableResolver 解析白名單欄位及裝置 context；沒有任意欄位替換、run／step environment mapping 或 attempt context。Executor 已繼承 `os.environ`，並注入 `DEVICE_TEST_RUNNER_ROOT` 與 `RUN_ARTIFACT_DIR`；這是既有 environment 基礎，應保留相容性。

新增 context 需沿用已建立的 run directory、stage 與 attempt 資訊，而不是再建立一套不一致的識別值。Retry 每次重新產生 attempt context；cleanup 使用自己的 stage／step context，並保留同一次 run 的資訊。

#### 驗收重點

* 同一靜態變數可用於多個支援欄位；未知引用與循環引用提供欄位位置明確的錯誤。
* 規定替換後的型別驗證：完整 scalar 引用與字串內插分開處理，不能讓字串替換繞過 timeout 等欄位的驗證。
* Host environment 缺值有明確錯誤或顯式預設值；不修改 host 的 `os.environ`。
* Run／step environment 覆寫順序可測試，保留的 runner environment 與 context 不可被使用者冒用。
* Attempt number 隨 retry 更新，run ID 與 run directory 在同次執行中維持一致。
* 尚未建立 run directory 時，不允許用它反過來決定自身位置；final validation 不可引用已失效或含糊的 attempt context。
* Environment 值傳入 subprocess 時保留原值；對 command 字串內插明確定義 quoting 責任，避免把資料誤當 shell 語法。
* Report 不直接序列化整份 host environment，敏感值不因模板診斷而被列印。
* 不含新語法的既有 YAML 與 `$RUN_ARTIFACT_DIR` scripts 維持既有行為。

#### 範圍限制

初期不包含跨 step output 引用、secret manager、條件式、迴圈或完整 template language。這些功能需要額外定義資料依賴與失敗語意，可在 job／keyword-driven 階段另行規劃。

#### 狀態

Planned

#### v1.7.3 — Configuration Validation

Implemented：ConfigLoader 依序驗證 schema、建立 dataclass、驗證跨欄位關係。未知欄位、不合法型別、重複名稱與無效 artifact 約束在執行前失敗。省略階段載入空 steps。見 [設定驗證](variables/configuration_validation.md) 與 [測試矩陣](test_matrix/test_matrix_v1.7.3.md)。JSON Schema 匯出、完整 Python API 驗證及 resolved-config 驗證仍待規劃。


#### v1.7.4 — Execution Manifest

Implemented：命令執行前保存設定快照、canonical JSON SHA-256、平台資訊與 PREPARED 狀態；結果保存後更新為 COMPLETED。見 [Manifest 契約](variables/executioin_manifest.md) 與 [測試矩陣](test_matrix/test_matrix_v1.7.4.md)。

### v1.7.5 — Execution Reliability and Safe Finalization

#### 目標與範圍

修正 v1.7.4 manifest 的遮罩與失敗處理缺口，建立可供後續 CLI、provenance 與重現執行沿用的收尾保證。

* [x] 修正多環境值遮罩迴圈的 early return，加入多候選值、重複值與重疊值的回歸測試。
* [x] 補齊 manifest／result 寫入失敗與狀態順序測試：命令執行前完成 PREPARED 保存，結果成功保存後才可標記 COMPLETED。
* [x] 實作 exception-safe finalization，涵蓋執行例外、取消、逾時與收尾寫入失敗；保留原始失敗原因與收尾錯誤，必要 cleanup 仍會嘗試執行。

#### 驗收與依賴

以失敗注入驗證初始 manifest 寫入失敗時不啟動命令、結果寫入失敗時不回報成功，以及各種中斷路徑的 cleanup 與狀態順序。沿用 v1.6.3 cleanup 基礎，並為 v1.8 CLI 的 exit code／報告行為建立可整合驗證的契約。

已確認會造成 secret 洩漏、必要結果遺失或成功狀態誤報的缺陷列為發佈阻擋項，須在 v1.7.4 或任何後續版本發佈前先行修正並通過回歸測試；必要修正應提前納入待發佈版本，不等待 v1.7.5。

#### 狀態

Implemented。套件最低需求為 Python 3.11，CI 單元測試矩陣涵蓋 Python 3.11 至 3.14。尚待確認遠端矩陣、其他平台及發佈。見 [v1.7.5 完成條件](definition_of_done/definition_of_done_v1.7.5.md) 與 [測試矩陣](test_matrix/test_matrix_v1.7.5.md)。

### v1.7.6 — Semantic Fingerprint

#### 目標與範圍

* [x] 定義與 run directory 無關的 semantic fingerprint，保留既有設定快照 hash 的用途與相容性。
* [x] 明確定義 canonicalization、納入欄位與排除的 runtime 欄位；保留影響執行語意的路徑與參數差異。
* [x] 在 manifest 記錄 fingerprint 與演算法／契約版本，供後續比較與重現檢查使用。

#### 驗收與依賴

依賴 v1.7.5 的可靠保存。相同語意設定在不同 run directory 得到相同 fingerprint；影響執行語意的設定變動會改變該值。測試須同時涵蓋 runtime 路徑排除與有效輸入差異，不能單純移除所有路徑欄位。

#### 狀態

Implemented。見[語意指紋契約](variables/semantic_fingerprint.md)。

### v1.7.7 — Execution Provenance

#### 目標與範圍

* [x] 保存 Git commit 與 working-tree dirty 狀態、腳本與 APK 的內容雜湊，以及 Runner／相關工具版本。
* [x] 定義需追蹤的輸入與工具如何宣告、蒐集時機，以及未提供、不適用、無法取得時的表示方式。
* [x] 將設定 fingerprint 與實際輸入版本共同記錄，明確區分設定相同與執行依賴相同。

#### 驗收與依賴

依賴 v1.7.6 的設定身分契約。驗證腳本／APK 內容變更、Git dirty 狀態、工具版本差異，以及非 Git 環境和版本資訊缺失時的報告；蒐集程序須有時間上限，且不得額外暴露敏感值。

#### 狀態

Implemented。見[執行依賴契約](variables/execution_provenance.md)。

* [x] 分別驗證工具名稱與版本查詢參數，並以 basic_sample.yaml 測試載入。
* [x] 驗證 worker 逾時、非零退出與無效 JSON 時仍可完成測試，並確認缺少工具時保留其他觀測值。見[測試矩陣](test_matrix/test_matrix_v1.7.7.md)。

### v1.7.8 — Secret Management

#### 目標與範圍

* [x] 定義 secret 宣告、來源引用與 subprocess 注入方式，以及缺值時的失敗行為。
* [x] 定義設定快照、manifest、診斷訊息與 stdout／stderr 的遮罩政策，避免保存 secret 原值。
* [x] 定義 artifacts 的處理邊界、保存與存取責任，以及外部 secret provider 的擴充介面。
* [x] 定義 secret 變更對 fingerprint 與重現檢查的影響，避免將可猜測 secret 的雜湊當作公開識別值。

詳見[密鑰管理](variables/secret_management.md)與[測試矩陣](test_matrix/test_matrix_v1.7.8.md)。後續需評估 worker 環境隔離與報告全欄位遮罩。

#### 驗收與依賴

依賴 v1.7.5 遮罩修正，並整合 v1.7.6～v1.7.7 的身分與來源契約。以可辨識的測試 secret 驗證正常、失敗、取消與診斷路徑；subprocess 收到原值，受管理輸出遵循遮罩政策。對外部工具自行寫入的 artifacts 明確記錄限制與處理責任。外部 secret 服務的個別 adapter 依實際需求安排。

#### 狀態

Planned。現有 environment 引用與 manifest 遮罩不代表完整 secret 管理已完成。

### v1.7.9 — Reproducible Execution

#### 目標與範圍

* [ ] 定義可供重新執行的設定、腳本／APK、工具版本與來源資訊契約，以及必要輸入的保存或取得方式。
* [ ] 先提供 Python API 的重現入口，v1.8 再提供已安裝 CLI 入口；執行前檢查輸入雜湊、工具相容性與必要依賴，缺失或不相容時提供診斷。
* [ ] Secret 重新由授權來源注入，不從歷史產物還原明文；重新執行建立新的 run，並記錄原始 run 的關聯。
* [ ] 建立受控範例與整合測試，記錄裝置狀態、外部服務及環境差異造成的重現限制。

#### 驗收與依賴

依賴 v1.7.5～v1.7.8；核心重現 API 可獨立驗收，CLI 整合在 v1.8 驗收。於不同 run directory 依保存資訊重新執行無裝置範例，確認設定身分與輸入版本可比對；缺少輸入、版本不符或 secret 不可取得時，不啟動測試命令。裝置範例另行記錄硬體驗證結果。

#### 狀態

Planned。重現執行的驗收以輸入與流程可重建為範圍，量測結果的一致性須依裝置與測試領域另訂容許條件。

### v1.7.x 發佈驗證與里程碑順序

已實作 v1.7.5 可靠性、v1.7.6 fingerprint、v1.7.7 provenance 與 v1.7.8 secret 管理。後續順序為 v1.7.9 重現執行，再由 v1.8 提供獨立的安裝與 CLI 介面。可靠性中的發佈阻擋修正須優先處理；各版本可獨立驗收，v1.9 Recorder Lifecycle 可在可靠性基礎穩定後平行規劃，無須等待全部重現能力完成。

以下檢查適用於各待發佈版本，逐版記錄證據：

* [ ] 乾淨安裝、必要 CI／lint／coverage 與支援平台驗證。
* [ ] 該版範例與整合測試；涉及 Android／裝置的能力另附外部 demo／硬體結果。
* [ ] 更新該版完成條件、測試矩陣與 CHANGELOG，確認預定 tag、GitHub Release 及 issue／milestone 狀態。

本機測試通過不等同完成發佈，以上版本均未宣告發佈驗證完成。

### v1.8 — Installable CLI

#### 目標

在 v1.7.x 設定、安全性與可追溯性基礎之後、v1.9 Recorder Lifecycle 之前，提供安裝套件後即可使用的 `device-test-runner` 指令，讓使用者與 CI 不必依賴 repository 根目錄的 `main.py`。

CLI 橫跨套件安裝、使用者介面、exit code 與發佈驗證，因此安排為獨立 minor 里程碑。依賴 v1.7.5 的可靠性契約；run／validate 可先行開發，重現入口依 v1.7.9 API 整合。

#### 功能範圍

* 將 CLI 放入 `runner` 套件，透過 package script 註冊 `device-test-runner` entry point。
* 提供 `run --config <path>`，沿用 lifecycle、取消、cleanup、manifest 與報告行為。
* 提供 `validate --config <path>`，執行設定載入、schema 與跨欄位驗證，不執行裝置命令；需要 run directory 的 runtime 解析留到 run 階段。
* 整合 v1.7.9 的重現 API，定義 CLI 參數、原始 run 關聯與依賴檢查錯誤行為。
* 提供 `--help` 與 `--version`，版本與已安裝套件一致。
* 定義穩定 exit code：成功為 0，測試失敗、逾時與設定錯誤為非 0，取消為 130；修正目前 TIMED_OUT 回傳 0 的行為。
* 定義外部設定、腳本與工作目錄的路徑解析，移除 CLI 對 source checkout 的依賴，保留既有 `main.py --config` 的相容入口。

#### 預期用法

以下為規劃介面，尚未實作：

```bash
device-test-runner --version
device-test-runner validate --config configs/hello.yaml
device-test-runner run --config configs/hello.yaml
```

#### 驗收重點

* 在乾淨虛擬環境安裝 wheel 後，於 checkout 以外的目錄驗證 help、version、validate 與無裝置 run。
* 覆蓋設定錯誤、PASSED、FAILED、TIMED_OUT 與真實 SIGINT 的 exit code，確認受控收尾保留報告。
* Release workflow 增加已安裝 CLI 的 smoke test，README 更新 pip 安裝後的快速開始。

#### 狀態

Planned。目前只有 source checkout 的 `python main.py --config ...` 入口；report、batch、device 與 keyword 子命令依後續功能進度擴充。

### v1.9 — Recorder Lifecycle

#### 目標

支援 background recorder 與 foreground scenario 同時運作。

#### 執行流程

```text
start recorder
    ↓
wait until recorder is ready
    ↓
execute scenario
    ↓
stop recorder
    ↓
collect recorder artifacts
```

#### 功能範圍

* RecorderConfig
* RecorderController
* background process start
* readiness detection
* recorder startup timeout
* recorder process state
* recorder stdout／stderr capture
* recorder stop command
* graceful recorder shutdown
* force kill fallback
* recorder artifacts collection
* recorder failure propagation

#### Possible Readiness Strategies

* fixed delay
* log keyword detection
* output file creation
* health command
* process running check

相關技術：Background process、process synchronization、readiness、start／stop lifecycle、concurrent execution、resource ownership。

#### 狀態

Planned

### v1.10 — Hook and Teardown Guarantees

v1.6.3 負責 cancellation-aware cleanup 的基礎 scope、timeout 與 partial policy；本版本在其上擴充可重用 hooks、recorder 整合與多重錯誤呈現，避免重複實作相同的取消清理機制。

#### 目標

確保即使 setup 或 scenario 失敗，必要的 cleanup 仍會執行。

#### 功能範圍

* always-run teardown
* always-run global teardown
* cleanup hooks
* failure hook
* post-step hook
* lifecycle interruption handling
* multiple failure preservation
* primary failure 與 cleanup failure 分離
* teardown results 寫入 report.json

#### Failure Example

```text
setup: PASSED
scenario: FAILED
teardown: PASSED
global_teardown: PASSED
final status: FAILED
```

另一種情況：

```text
scenario: FAILED
teardown: FAILED
final status: FAILED

primary_error:
  scenario command failed

cleanup_errors:
  teardown command failed
```

相關技術：try／finally、failure preservation、cleanup guarantees、hooks、multi-error reporting。

#### 狀態

Planned

### v1.11 — Execution Summary

#### 目標

提供可讀、可查詢的完整 execution summary。

#### 功能範圍

* RunSummary
* stage duration summary
* total duration
* passed step count
* failed step count
* skipped step count
* retry count
* timeout count
* validation summary
* recorder summary
* first failure
* failure category aggregation
* console summary
* JSON summary
* exit code strategy

#### Example Summary

```text
Test Case: power_idle_test
Device: ABC123
Status: FAILED
Duration: 125.3 seconds

Stages:
- global_setup: PASSED
- setup: PASSED
- scenario: FAILED
- teardown: PASSED
- global_teardown: PASSED

Steps:
- Passed: 6
- Failed: 1
- Skipped: 0
- Retried: 2

First Failure:
- Stage: scenario
- Step: run_idle_scenario
- Exit Code: 1
```

相關技術：Aggregation、reporting model、observability、diagnostics、exit code design。

#### 狀態

Planned

### v1.12 — Job Definition and Job Instance

#### 目標

區分「可重複使用的工作定義」與「某一次提交的執行工作」，讓 batch、matrix 與後續遠端 dispatch 共用同一個 job 契約。

| 概念 | 責任 | 範例 |
| --- | --- | --- |
| Job Definition | 描述要執行的測試設定、參數與產物規則；可重複使用 | `power_idle` 測試定義 |
| Job Instance | 某次提交產生的具體工作；具有唯一 job ID、解析後的參數與執行狀態 | 在 ABC123 執行 power_idle，duration=60 |
| Run | Instance 呼叫 runner 後產生的實際執行與報告 | lifecycle、step attempts、result.json |

Definition 本身沒有執行狀態。同一 Definition 可產生多個 Instances；初期一個 Instance 對應一次 Run，step retry 仍屬於該 Run，不建立新的 Instance。整個 job 的重新執行另建立 Instance，並保留來源關聯。

#### 功能範圍

* 定義 JobDefinition、JobInstance 與唯一 job ID。
* Instance 保存 definition 識別／設定快照、解析後參數與 run artifact directory，避免 definition 修改後無法還原執行條件。
* 定義 queued、running、completed 等 job 狀態，與 Run 的 PASSED／FAILED／CANCELLED／TIMED_OUT 結果分開；未開始即取消的 Instance 不必產生 Run。
* 先以單一 Instance 呼叫現有 DeviceTestRunner，不加入 matrix、並行或遠端執行。
* 沿用 v1.7.x 的參數解析基礎；Instance 開始前完成設定解析與驗證。

#### 驗收條件

* 相同 Definition 提交兩次會得到不同 job IDs，且能分別查詢狀態與結果。
* 修改 Definition 不會改變已建立 Instance 的設定快照。
* 可區分 job 尚未執行、執行完成與測試結果失敗；step retry 不增加 Instance 數量。

#### 狀態

Planned

### v1.13 — Batch Runner and Matrix Expansion

#### 目標

將一份 Job Definition 依參數組合展開成多個 Job Instances，再以 batch 統一執行與彙整結果。參考 GitHub Actions `strategy.matrix` 的使用方式，但不承諾完整相容其語法。

目前 [CI workflow](../.github/workflows/ci.yml) 的 unit-tests 使用 python-version matrix，分別執行 Python 3.11、3.12 與 3.13。Runner 的規劃則把這個展開概念用於 device、scenario 參數等測試維度；CI matrix 與 Runner matrix 是不同層的工作。

```text
Job Definition + Matrix
        ↓ 展開並驗證
Job Instance A
Job Instance B
Job Instance C
        ↓ 預設逐一執行
各自的 Run / Artifacts
        ↓
Batch Summary
```

#### 規劃語法範例

以下是尚未實作的示意設定，不能直接交給目前的 ConfigLoader。正式 schema 與參數綁定方式需在實作前確認。

```yaml
job:
  definition: power_idle
  config: configs/power_idle.yaml
  strategy:
    matrix:
      device_serial: [ABC123, XYZ789]
      duration_seconds: [60, 300]
```

兩個 device_serial × 兩個 duration_seconds 產生四個 Instances：

| Instance | device_serial | duration_seconds |
| --- | --- | --- |
| A | ABC123 | 60 |
| B | ABC123 | 300 |
| C | XYZ789 | 60 |
| D | XYZ789 | 300 |

每個 Instance 保存一組參數與獨立輸出目錄。device_serial 的綁定必須同時更新裝置 metadata 與實際命令參數，不能只改報告欄位。

#### 實作與學習順序

1. 先支援明確列出的 Instance 清單，以單程序逐一執行並輸出 Batch Summary。
2. 再支援 matrix 各維度的笛卡兒積，定義穩定的展開順序、組合上限、參數型別與唯一 Instance 身分。
3. 接著加入 exclude（移除匹配組合）與 include（加入完整且通過驗證的參數組合）。初期 include 不做隱含合併，並明確決定重複組合的處理方式。
4. 定義 batch cancellation 與 fail-fast：預設一個 Instance 失敗仍執行其他工作；選擇 fail-fast 時先停止啟動待執行工作，保留各 Instance 結果。

Matrix 只決定「有哪些工作」，不代表同時執行。並行度由 v1.14～v1.16 的 executor、limit 與 resource ownership 控制。

#### 驗收條件

* 上述 2 × 2 matrix 產生四個參數快照與不同 job IDs，並按序執行。
* 每個 Instance 的 status、result.json 與 artifacts 能獨立追蹤；單一失敗不會覆蓋其他結果。
* 無效參數在啟動程序前被拒絕；取消 batch 後不啟動剩餘工作，已執行的結果仍保留。

#### 狀態

Planned

### v1.14 — Multi-Process Execution

#### 目標與範圍

在已驗證的 Instance／batch 契約上，讓獨立工作可由不同本機程序執行。先驗證兩個不使用裝置或使用不同資源的 Instances，隔離輸出、結果回傳與取消 token。正常 batch 預設仍為逐一執行，直到 concurrency limit 與 device ownership 完成。

驗收需確認不同程序的 artifacts 不互相覆蓋，子工作失敗可被 batch 收集，取消可到達正確 Instance。多程序不允許略過裝置互斥；同裝置並行須等 v1.16 的資源管理。

#### 狀態

Planned

### v1.15 — Concurrency Limit

#### 目標與範圍

限制 batch／matrix 同時執行的 Instance 數量，預設為 1。可借用 `strategy.max-parallel` 的概念；正式欄位名稱待 schema 確認。執行中的工作完成後才啟動下一個，避免一次展開大量組合就啟動大量程序。

定義並行時的 fail-fast 與取消傳遞：停止新增工作後，如何讓正在執行的 Instances 受控收尾。驗收需證明執行數不超過上限、待執行工作可取消、不同 job 的狀態與結果仍可區分。

Concurrency limit 只限制數量，不保證兩個工作不使用同一裝置；正式啟用裝置並行需搭配下一階段的 lock。

#### 狀態

Planned

### v1.16 — Resource / Device Lock

#### 目標與範圍

以 resource key（例如 device serial）管理 Instance 的資源取得、持有與釋放，避免 matrix 中不同參數的工作同時操作同一裝置。先支援單機 lock，再於 v2.x 擴充遠端 ownership。

驗收需確認同裝置工作依序執行、不同裝置可在 concurrency limit 內並行。取消或失敗後須在 cleanup 與程序收尾完成後才釋放資源；程序狀態不明時不直接將裝置標記為可用。

這些能力完成後，v1.17～v1.20 依序補上單機監控、歷史查詢與安全復原；v2.x Controller／Worker 再沿用 Job Definition、Job Instance、Batch Summary、資源及監控契約，增加 transport 與 scheduler。

#### 狀態

Planned

### v1.17 — Monitoring + Failure Alert

#### 目標

先讓實驗狀態透明：在單機執行期間持續呈現工作進度與各元件健康狀態，異常時提供可追蹤的告警。沿用 v1.9 recorder lifecycle、v1.12 Job Instance 與 v1.13 batch 的識別及進度資訊。

#### 功能範圍

* 提供可查詢的即時 status snapshot 與 CLI monitor，包含 Job、Device、Workstation、Iteration、Current Step、Elapsed 和 Last heartbeat。
* Iteration 表示同一實驗定義的第幾次重複執行／總次數，與 step retry attempt 分開；未設定重複執行時顯示 `1 / 1`，沿用 batch Instance 關聯。
* 分開呈現 Process、Device、Recorder、Artifact 狀態，不以程序仍存活推論裝置或 recorder 健康。
* Runner 回報 heartbeat；device／recorder 健康由可設定的 probe 或 adapter 提供。每項觀測保留時間，未提供 probe 或資料過期時顯示 UNKNOWN／STALE。
* Artifact 更新狀態依寫入時間／大小變化觀測；停滯門檻由 scenario 設定，不將尚未到預期輸出時機的檔案視為失敗。
* 支援 process failure、device offline、recorder unhealthy、artifact stalled 與 heartbeat overdue 告警；提供可設定門檻、去重與恢復通知。
* 初期提供 console 與本機結構化告警紀錄，保留 job／run／step／attempt 識別、時間與原因；此階段先回報異常，不觸發自動復原。

#### Monitor 範例

以下為規劃中的顯示格式，尚未實作。

```text
Job: power_test_001
Device: Pixel_A
Workstation: WS_03

Iteration: 2 / 3
Current Step: youtube_power
Elapsed: 01:24:35

Process: RUNNING
Device: ONLINE
Recorder: HEALTHY
Artifact: UPDATING

Last heartbeat: 5s ago
```

#### 驗收條件

* 長時間 step 執行中仍能查詢進度；elapsed 以 monotonic clock 計算，正常完成、失敗、取消與逾時均有最終 snapshot。
* 模擬裝置離線、recorder 異常、artifact 停滯與 heartbeat 過期時，可在設定門檻內告警，並保留最後觀測時間；同一持續異常不反覆洗版。
* Probe 或 monitor 輸出失敗不阻止 runner cleanup 與結果保存；監控故障本身可被辨識。

#### 狀態

Planned

### v1.18 — Execution History

#### 目標

讓失敗可以追溯，將既有的單次 run 報告擴充為可跨 run 查詢的本機執行歷史。

#### 既有能力與新增範圍

v1.2 與 v1.5.x 已保存 run artifacts、每次 attempt 的 stdout／stderr、failure type 與結果；目前 `result.json` 也包含 metadata、summary 與 cleanup_summary。本版沿用這些資料，不重做 attempt history 或報告產生。

* 建立持久化本機 history 索引，關聯 Job Definition／Instance、run、device、workstation、iteration 與 artifacts 路徑。
* 保存 v1.17 的狀態轉換、告警及其恢復事件，形成有時間戳記的 execution timeline。
* 依 job、device、時間範圍、最終狀態及 failure type 查詢；可定位失敗 stage／step／attempt 並開啟對應 log 與 artifact。
* 保留設定快照與來源關聯；區分 step retry、實驗 iteration 與整個 job 重新執行。
* 定義索引重建、保留期限與中斷紀錄處理；無法確認結果的工作標記 UNKNOWN／待確認，不能直接當作失敗或成功。

#### 驗收條件

* Runner 重啟後仍能查詢歷史；兩次執行相同 definition 的工作可分別追溯設定、告警、attempts 與輸出。
* 中斷執行及遺失 artifacts 的歷史紀錄仍可查詢，並明確呈現資料缺失。

#### 狀態

Planned

### v1.19 — Policy-Based Recovery

#### 目標

只自動處理安全且可恢復的異常，先建立可稽核的 recovery decision 與受控動作，再開放 scenario 自動重跑。

#### 功能範圍

* 沿用既有 FailureType，依 scenario、failure type、目前 stage、資源 ownership 與健康觀測判斷是否允許 recovery；預設拒絕，僅開放明確 allowlist。
* Recovery action 由 domain adapter／script 提供，例如重新探測連線或恢復已停止的 recorder；每項動作須定義前置條件、冪等性、時間預算、次數上限與完成後驗證。
* 執行前確認受管理程序已收尾且資源仍由該 job 持有；狀態 UNKNOWN、ownership 不明、取消中或無法確認安全條件時，保留告警並交由人工處理。
* Recovery 沿用 cancellation／cleanup 契約，不清除原始失敗證據、不覆蓋主要失敗原因；動作、決策理由與驗證結果寫入 v1.18 history。
* 明確區分 recovery 與 retry：恢復連線或 recorder 健康不代表原本的量測資料有效，也不自動重跑 scenario 或將失敗改成成功。

#### 驗收條件

* Allowlist 內的可恢復異常完成動作並通過健康驗證；未授權、不可恢復或狀態不明的異常不執行動作。
* Recovery 失敗、逾時或取消時仍有界收尾，保留原始 failure、動作結果與 artifacts，且不形成無限復原迴圈。

#### 狀態

Planned

### v1.20 — Validated Scenario Auto Retry

#### 目標

在監控、歷史與 recovery policy 可驗證後，只針對經過驗證的 Scenario 與 Failure Type 組合開放自動重試。

#### 既有能力與新增範圍

v1.5.1～v1.5.3 已有 artifact-aware retry、failure classification、`retry_on` allowlist、次數上限與 delay；v1.6.x 提供取消、timeout 與程序清理。本版補上 scenario 層的安全准入與重跑契約，沿用現有 step retry，避免重複建立機制。

* 建立經驗證的 scenario × failure type allowlist，附驗證依據、適用設定版本與可重跑範圍；未驗證的組合不自動重跑。
* 明確選擇 step 或整個 scenario 的 retry boundary；scenario 重跑前須驗證 cleanup、裝置狀態重置、recorder lifecycle 與 artifact 隔離，避免重複量測或副作用。
* 組合 recovery 與 retry decision：需要 recovery 的異常先完成並驗證復原，才允許下一次執行；單純符合 `retry_on` 不代表 scenario 重跑安全。
* 設定 scenario retry 次數、delay／backoff 與總時間預算，限制與既有 step retry 的累積次數；取消或預算耗盡後不啟動下一次執行。
* 每次 scenario 重跑保留獨立輸出與來源關聯，記錄觸發 failure、policy decision、recovery 和最終結果；不將 retry 次數混入實驗 iteration。

#### 驗收條件

* 已驗證組合能在清理及必要復原完成後重跑，保留所有失敗與成功紀錄；未驗證組合維持失敗並告警。
* 驗證 recorder 不重複啟動、舊程序不殘留、artifacts 不覆蓋；重試耗盡、recovery 失敗、取消及總預算耗盡均可停止並產生可追溯結果。

#### 狀態

Planned

### v2.0 — Controller and Worker

#### 目標

將單機 Device Test Runner 擴展為可進行 remote execution 的分散式測試系統。

#### High-Level Architecture

```text
User / CLI / Web UI
        ↓
Controller
        ↓
Scheduler / Dispatcher
        ↓
Worker
        ↓
Device + Recorder + Test Scripts
```

#### Controller Responsibilities

* 接收 execution request
* 驗證 request
* 選擇 worker
* dispatch test run
* 追蹤 worker state
* 追蹤 run state
* 收集 execution result
* 處理 worker disconnect
* 提供 execution history

#### Worker Responsibilities

* 回報 worker capability
* 回報 device inventory
* 接收 execution request
* 執行 local Device Test Runner
* 上傳 artifacts
* 回報 progress
* 回報 final result
* 處理 cancellation

#### 功能範圍

* Controller
* Worker
* ExecutionRequest
* WorkerState
* RunState
* job queue
* dispatch mechanism
* worker registration
* heartbeat
* remote execution
* artifact upload
* result synchronization
* basic scheduling policy
* retry on worker failure

#### v2.x 實作順序

將 SSH、Worker script、Worker Agent 與 Scheduler 納入同一條版本路徑。先以一台 Linux Controller 與一台 Mac 驗證 remote execution，確認工作與結果契約後才加入網路服務；先掌握單一遠端 job 的狀態，再擴充多 worker、排程與故障復原。

前面的 High-Level Architecture 是 v2.x 最終方向，不是 v2.0 的全部範圍。以下版本均為規劃，尚未實作。各版以驗收條件作為進入下一階段的依據。

| 版本 | 執行路徑／主要能力 | 學習重點 | 依賴 |
| --- | --- | --- | --- |
| v2.0.0 | Linux Controller → SSH → Mac → command | SSH、遠端程序、exit code、輸出串流 | 穩定的單機 runner |
| v2.1.0 | Linux Controller → SSH → Mac Worker script → command | Job 契約、狀態檔、結果收集 | v2.0 連線與命令執行 |
| v2.2.0 | Linux Controller → REST → Mac Worker Agent → command | HTTP API、常駐服務、非同步狀態與取消 | v2.1 Job 與結果契約 |
| v2.3.0 | Controller → 多個 Worker Agents | Registration、capability、heartbeat、offline detection | v2.2 單 worker API |
| v2.4.0 | Controller → Scheduler → Worker Agent → Device | Queue、資源分配、device lock、並行限制 | v2.3 Worker inventory |
| v2.5.0 | 遠端工作復原與安全重送 | 持久化狀態、冪等、故障處理 | v2.4 Dispatch 與資源 ownership |
| v2.6.0 | 集中 artifacts 與 execution history | 儲存、索引、上傳復原與查詢 | 穩定的 job ID 與狀態模型 |

##### v2.0.0 — SSH 直接執行

```text
Linux Controller → SSH → Mac → command
```

**範圍：** 一個 controller、一台固定 Mac、一次一個同步工作。先執行 echo 等簡單命令，再透過 SSH 呼叫既有 Device Test Runner。使用 SSH key，明確指定遠端工作目錄與命令環境；保存 stdout、stderr、exit code 與連線錯誤。

**驗收：** Linux 可在 Mac 執行成功與失敗命令並取得結果；能區分連線失敗與命令非零退出。執行真實裝置命令前，先通過不需要裝置的範例。

**階段限制：** SSH 斷線不代表遠端程序已停止。先記錄此限制，不承諾斷線復原或自動重試，也不在此階段加入 agent、queue 或 scheduler。

##### v2.1.0 — SSH Worker script 與工作契約

```text
Linux Controller → SSH → Mac Worker script → command
```

**範圍：** Worker script 接收 job ID 與 configuration，建立獨立 job 目錄並呼叫本機 runner。定義 ExecutionRequest、RunState、result schema 與執行紀錄；以 SSH／SCP 收集 result.json 和必要 artifacts。保留同步 dispatch，另提供依 job ID 查詢狀態與提出取消的 script 入口。

**驗收：** 同一請求不會因重複啟動而產生兩個並行工作；controller 能取得報告、log 與明確的 job 狀態。連線中斷後可重新查詢 job，無法確認結果時標記 unknown，不能直接判定失敗並重跑。取消入口須能識別指定 job，透過 runner 的取消流程收尾。

**學習順序：** 先固定 request／result 契約，再處理 job 身分、狀態與取消。下一版沿用契約，將 SSH script 入口改為服務 API。

##### v2.2.0 — 單一 Worker Agent 與 REST API

```text
Linux Controller → REST → Mac Worker Agent → command
```

**範圍：** Mac 常駐 Worker Agent 提供 submit、status、cancel、result API。提交後回傳 job ID，controller 透過 polling 查詢，避免 HTTP request 綁住整次測試。初期一次執行一個 job，忙碌時明確拒絕新工作；先驗證呼叫端身分並限制可提交的工作範圍。

**驗收：** API timeout 不會被當成 job 失敗；可查詢執行中的 job、取消並取得最後結果。重複 submit 不會重複執行；agent 重啟後至少能辨識遺留工作並標記待確認狀態。

**通訊選擇：** 先使用 REST／JSON，方便沿用現有 Python 與 JSON 報告並透過一般 HTTP 工具除錯。若後續出現明確的串流、型別契約或效能需求，再評估 gRPC；先不維護兩套 dispatch 協定。

##### v2.3.0 — 多 Worker、註冊與健康狀態

**範圍：** 加入 worker ID、registration、WorkerState、capability、device inventory 與 heartbeat。Controller 可指定 worker，或依 capability 選擇一個可用 worker；保持每個 worker 一次一個 job，不先加入複雜排程。

**驗收：** 至少兩個 workers 可註冊、回報能力並接收各自的工作。Heartbeat 逾期的 worker 不再接收新工作；失聯時既有 job 標記 unknown／待確認，恢復連線後能查詢，而非自動重跑。

**學習順序：** 先建立可信的可用資源資訊，再讓 scheduler 據此分派。

##### v2.4.0 — Scheduler、Queue 與 Device 分配

```text
Controller → Scheduler → Worker Agent → Device
```

**範圍：** 引入 job queue、FIFO 基本排程、capability matching 與可用 worker 選擇。沿用 v1.x 的 concurrency limit／device lock 基礎，定義遠端裝置預約與 ownership；初期每台 worker 維持單 job，再逐步增加並行度。

**驗收：** 無可用資源時工作留在 queue；資源釋放後才 dispatch。同一裝置不會被兩個 job 同時使用；排隊工作可取消。Worker 失聯時不立即釋放可能仍被遠端程序使用的資源，須先確認 ownership 與執行狀態。

**學習順序：** 先完成可預測的 FIFO 和互斥，再考慮 priority、負載平衡或更進階 scheduling policy。

##### v2.5.0 — 故障復原與重送規則

**範圍：** 持久化 job state，處理 controller／agent 重啟、網路中斷、dispatch acknowledgement 遺失與結果回傳失敗。定義 reconciliation、冪等 job ID、資源回收與 retry on worker failure 的條件。

**驗收：** 重啟後能恢復查詢與排程；已完成或仍執行的 job 不因重送而重複執行。只有確認原工作已停止、且任務允許重試時才重新分派。裝置操作可能有副作用，不能把失聯一律當成可安全重試。

##### v2.6.0 — 集中 Artifacts 與 Execution History

沿用 v1.18 的本機 history 與事件契約，本版擴充跨 worker 的集中儲存及查詢。

**範圍：** 在 v2.1 已可取得報告與檔案的基礎上，加入集中 report storage、artifact upload 狀態、上傳重試、execution history 與查詢索引。以 job ID 關聯 run、worker、device 與 artifacts。

**驗收：** Controller 可查詢歷史結果與下載產物；工作結果與 artifact 傳輸狀態分開呈現。上傳失敗可單獨重試，不重跑裝置測試；缺少或部分 artifacts 保留診斷資訊。

相關技術：Distributed systems、controller／worker architecture、dispatch、remote execution、state machines、failure recovery、resource scheduling。

#### 狀態

Future

## Keyword-Driven Direction

Keyword-Driven 是 Device Test Runner 的另一條重要發展方向。

它不一定要等到 v2.0 才開始，但應建立在穩定的 lifecycle、executor 與 artifact foundation 上。

### 目標

讓不熟悉 Python 或 Bash 的 Lab 成員，可以使用高階 domain keywords 組合測試流程。

#### Example

```yaml
scenario:
  steps:
    - keyword: flash_device
      arguments:
        image: build_12345.zip

    - keyword: start_power_recorder
      arguments:
        sampling_rate: 1000

    - keyword: set_brightness
      arguments:
        level: 50

    - keyword: play_video
      arguments:
        duration_seconds: 300

    - keyword: stop_power_recorder
```

### Planned Components

* KeywordRegistry
* KeywordExecutor
* KeywordDefinition
* KeywordContext
* KeywordResult
* Domain Keyword Library
* parameter validation
* keyword discovery
* keyword documentation
* keyword aliases
* reusable keyword composition

### Example Domain Libraries

```text
keywords/
├── android/
│   ├── adb_keywords.py
│   ├── app_keywords.py
│   └── system_keywords.py
├── power/
│   ├── recorder_keywords.py
│   └── measurement_keywords.py
├── device/
│   ├── flash_keywords.py
│   └── reboot_keywords.py
└── validation/
    └── artifact_keywords.py
```

### Design Principle

YAML 仍然是底層 scenario definition。

Keyword-Driven layer 應建立在 executor 與 lifecycle 之上，而不是取代原有 command execution。

```text
YAML
  ↓
Keyword Definition
  ↓
Keyword Registry
  ↓
Keyword Executor
  ↓
Command / Python Function / Remote Action
```

## Future Extensions

以下方向暫時不屬於近期核心版本，但可作為後續擴展。

### CLI Extensions

基礎安裝與 run／validate 入口安排於 [v1.8](#v18--installable-cli)。以下為依賴後續能力的擴充規劃，尚未實作。

* run scenario
* validate config
* list keywords
* list devices
* inspect report
* rerun failed test
* show execution summary

Example:

```bash
device-test-runner run --config configs/power_idle.yaml
device-test-runner validate --config configs/power_idle.yaml
device-test-runner keywords list
device-test-runner report show artifacts/run-001/report.json
```

### Web UI

* 建立 execution request
* 選擇 device
* 選擇 scenario
* 查看即時 log
* 查看 run status
* 下載 artifacts
* 查看 execution history
* 查看 worker state

Web UI 不應直接執行 domain logic，而應呼叫 Controller API。

### Device Inventory

* device serial
* product
* build
* Android version
* connection state
* assigned worker
* current reservation
* capability labels

### Scheduling

* FIFO
* device capability matching
* worker load balancing
* device reservation
* test priority
* retry scheduling
* maximum concurrent runs

### Observability

* structured logging
* execution metrics
* worker metrics
* device availability metrics
* failure rate
* average test duration
* retry rate
* timeout rate
* artifact validation failure rate

### Persistence

* execution history database
* worker registry
* device inventory
* artifact metadata
* test result history
* trend analysis

## Version Management Strategy

Device Test Runner 使用 Semantic Versioning：`MAJOR.MINOR.PATCH`

Example:

```text
v1.4.0
v1.4.1
v1.5.0
v1.5.1
v1.5.2
v1.5.3
v1.6.0
v2.0.0
```

### MAJOR

重大架構改變或不相容變更。

Example:

```text
v1.x single-machine runner
v2.0 controller／worker architecture
```

### MINOR

新增向下相容的功能。

Example:

```text
v1.4 artifact validation
v1.5 retry policy
v1.5.1 artifact-aware retry
v1.5.2 failure classification
v1.5.3 selective retry and artifact criticality
```

### PATCH

修正 bug 或小型改善。

Example:

```text
v1.4.1 fix file size validation
v1.4.2 fix report serialization
v1.5.2 add failure classification and diagnostics
v1.5.3 add selective retry and optional artifacts
```

## GitHub Project Mapping

每個 Roadmap version 對應一個 GitHub Milestone。

```text
Roadmap Version
    ↓
GitHub Milestone
    ↓
GitHub Issues
    ↓
Feature Branch
    ↓
Pull Request
    ↓
Merge to main
    ↓
Git Tag
    ↓
GitHub Release
```

### Example Milestone

`v1.4 Artifact Validation`

Related Issues:

```text
- Define ValidationResult model
- Define ValidationRule abstraction
- Implement FileExistsRule
- Implement MinimumFileSizeRule
- Implement ArtifactValidator
- Aggregate validation status
- Add unit tests
- Add integration tests
- Update architecture documentation
```

### Suggested Project Status

```text
Backlog
Todo
In Progress
Review
Done
```

## Definition of Done

每一個版本完成前，至少需要滿足：

* 功能已實作
* unit tests 通過
* integration tests 通過
* example YAML 可執行
* result.json 格式已確認
* error handling 已覆蓋
* README 或 docs 已更新
* CHANGELOG.md 已更新
* GitHub Issues 已關閉
* Milestone 已完成
* Git tag 已建立
* GitHub Release notes 已建立

## 開發優先順序

目前已實作 v1.7.8 密鑰管理。接下來的開發優先順序：

```text
1. 程序清理的平台驗證與發佈確認
2. v1.6.2 CLI timeout exit code、平台驗證與發佈
3. v1.6.3 cleanup 邊界測試與 v1.7.5 的 CI 矩陣驗證
4. 優先修正 v1.7.x 發佈阻擋缺陷；推進 v1.7.9 重現執行；接續 v1.8 Installable CLI；runtime context 依既有範圍持續補齊
5. v1.9 Recorder Lifecycle
6. v1.10 Hook and Teardown Guarantees
7. v1.11 Execution Summary
8. v1.12～v1.16 Job Definition／Instance、batch／matrix、multi-process、concurrency 與 device lock
9. 單機 execution model 穩定後進入 v2.0 Controller／Worker
```

近期不優先處理：

* 複雜 Web UI
* 多租戶權限
* Kubernetes
* 大型 message queue
* 過度抽象的 plugin system
* 過早的 microservices 拆分
* 完整 distributed scheduling

先完成單機 execution lifecycle，再擴充遠端執行。

## 長期方向

Device Test Runner 的長期目標，是從單機的測試流程執行器，逐步演化為 Device Validation Platform 的核心執行層。

```text
Scripts
   ↓
Runner
   ↓
Lifecycle
   ↓
Artifacts
   ↓
Validation
   ↓
Recorder Coordination
   ↓
Remote Worker
   ↓
Controller
   ↓
Device Test Platform
```
