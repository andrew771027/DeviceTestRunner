<p align="center">
  <img src="site/images/social-preview.jpg" alt="Device Test Runner" width="100%">
</p>

# Device Test Runner

Device Test Runner 使用 YAML 定義裝置測試流程，執行既有的 Bash、Python、ADB 等命令，並保存每次執行的輸出與 JSON 報告。它負責安排測試步驟、驗證輸出檔案，以及依設定重試失敗步驟；裝置操作仍由你的腳本處理。

目前版本為 **v1.7.8**。支援五階段測試流程、整次執行、清理範圍與步驟逾時、選擇性重試、輸出檔案驗證、程序群組清理、Ctrl+C 取消、靜態變數替換、host 環境變數引用、宣告式密鑰注入、裝置 runtime context 與執行依賴追蹤。

## 解決的痛點

- 測試命令散落在不同腳本：用 YAML 統一描述準備、測試與清理順序，沿用既有 Bash、Python 或 ADB 命令。
- 命令成功不代表產物正確：檢查檔案是否存在、大小、副檔名、目錄內容，以及 CSV／JSON 內容。
- 偶發失敗難以重現：依失敗類型重試，為每次嘗試保留獨立 stdout／stderr。
- 測試卡住或中途停止：設定逾時、提出取消請求，並依生命週期規則執行清理。
- 人工整理結果費時：每次執行產生獨立目錄與 JSON 報告，供檢查與自動化處理。

## 專案架構

```text
YAML Configuration
        ↓
Config Loader (schema → dataclasses → cross-field validation)
        ↓
RunnerConfig
        ↓
DeviceTestRunner
        ├── StaticVariableResolver (先解析裝置，再解析命令與路徑)
        ├── collect_provenance（建立 run directory 前擷取依賴）
        ├── Execution Manifest (命令執行前保存設定快照)
        ├── Lifecycle Orchestration
        ├── CleanupScope / scope watchdogs
        ├── CancellationToken
        ├── RetryPolicy
        ├── SubprocessExecutor
        ├── ArtifactManager
        ├── ArtifactValidator
        └── JsonReporter
                ↓
       execution_manifest.json / result.json / per-attempt logs / validation results
```

| 路徑 | 用途 |
| --- | --- |
| `main.py` | CLI 入口，載入設定並啟動測試 |
| `runner/` | 流程控制、命令執行、重試、取消、產物驗證與報告 |
| `configs/` | YAML 設定範例 |
| `scripts/` | 供測試流程呼叫的腳本 |
| `tests/` | 專案自動化測試 |
| `docs/` | 架構、測試、驗收與版本文件 |

詳細介面與執行流程見 [v1.7.8 架構](docs/architecture/architecture_v1.7.8.md)。

## 安裝

需要 Python 3.11 以上、4.0 以下。程序群組清理使用 POSIX signal API。平台驗證範圍見 [完成條件](docs/definition_of_done/definition_of_done_v1.7.8.md)。

### 從 GitHub Release 安裝

Release 成功後，從 [GitHub Releases](https://github.com/andrew771027/DeviceTestRunner/releases) 的對應版本下載 `.whl`。在下載目錄建立虛擬環境並安裝，以下 `1.7.8` 請替換為實際已發佈的套件版本：

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install ./devicetestrunner-1.7.8-py3-none-any.whl
python -I -c "import runner; print(runner.__file__)"
```

GitHub Release 附件是安裝來源；Actions artifact 是暫存建置產物。流程見 [Release Pipeline](docs/ci/ci_release.md)。

### 從 PyPI 安裝

對應版本成功發佈到 PyPI 後，在已啟用的虛擬環境使用 pip 安裝，不需 clone 專案或安裝 Poetry：

```bash
python -m pip install "devicetestrunner==1.7.8"
python -I -c "import runner; print(runner.__file__)"
```

請將 `1.7.8` 替換為實際已發佈的套件版本。PyPI 發佈流程與目前的驗證狀態見 [Trusted Publishing](docs/ci/ci_pypi_trusted_publish.md)。

目前 wheel 只包含 `runner` Python 套件，未包含根目錄的 `main.py`、`configs/` 與 `scripts/`，也尚未註冊 `device-test-runner` CLI。安裝後可透過 Python API 使用；下方快速開始仍須使用原始碼 checkout。正式 CLI 規劃見 [Roadmap v1.8](docs/roadmap.md#v18--installable-cli)。

### 從原始碼安裝與開發

需要 Poetry 2.x。在專案目錄執行：

```bash
git clone https://github.com/andrew771027/DeviceTestRunner.git
cd DeviceTestRunner
poetry install
```

Poetry 會建立虛擬環境，依 `poetry.lock` 安裝專案與開發依賴。後續指令都透過 `poetry run` 執行。

## 快速開始

將以下內容存為 `configs/hello.yaml`。此範例使用 POSIX shell 的 echo，不需要裝置。

```yaml
test_case: {id: hello, name: Hello Runner, description: Print one line.}
device: {serial: demo, product: demo, build: demo}
lifecycle:
  global_setup: {steps: []}
  setup: {steps: []}
  scenario:
    steps:
      - name: hello
        type: command
        command: echo hello
  teardown: {steps: []}
  global_teardown: {steps: []}
artifact:
  output_dir: artifacts
```

在專案根目錄執行：

```bash
poetry run python main.py --config configs/hello.yaml
```

到 `artifacts/` 下當次 run directory 查看 `result.json` 與 stdout／stderr logs。以 `summary.status` 判斷結果：PASSED、FAILED、CANCELLED 或 TIMED_OUT。TIMED_OUT 目前仍回傳 exit code 0，自動化需讀取報告。

需要憑證時，使用[密鑰設定](docs/user_manual.md#傳遞密鑰)將值傳給子程序。避免把原值放進命令或一般模板。外部腳本產生的檔案不會自動遮罩，上傳前請檢查內容。

完整操作、所有設定欄位的必填／選填、預設值、用途與範例，請閱讀 [使用手冊](docs/user_manual.md)。命令在 run directory 執行；引用專案腳本使用 `$DEVICE_TEST_RUNNER_ROOT`。ADB 等外部工具與裝置需自行準備，`device` 欄位提供報告資訊與模板引用，不會自動選擇裝置。

想觀察重試時，從專案根目錄執行 `poetry run python main.py --config configs/basic_sample.yaml`。這個 [Bash 模擬流程](docs/user_manual.md#模擬重試與產物驗證) 不需要裝置。即使測試通過，缺少宣告的腳本或 APK 仍會使依賴蒐集狀態顯示 `PARTIAL`。

靜態變數範例 [advance_sample.yaml](configs/advance_sample.yaml) 不需要裝置，會生成並驗證 CSV：

```bash
export ANDROID_SERIAL=emulator-5566
poetry run python main.py --config configs/advance_sample.yaml
```

`variables` 可在 step command、timeout_second 與 artifact validation path 中以 `${{ vars.NAME }}` 引用；`${{ run.dir }}` 提供當次絕對路徑。完整引用保留型別，YAML step timeout literal 接受正整數；完整模板解析後接受有限正整數或小數。語法與限制見 [靜態變數指南](docs/variables/static_variable_substitution.md)。

`device.serial`、step command 與 artifact path 可引用 `${{ env.NAME }}`。先在啟動 runner 的 shell 設定變數，例如 `export DEVICE_SERIAL=demo-001`。環境值以字串解析，每次 run 使用固定快照；缺少 serial 引用的變數時不建立 run directory。完整操作見 [環境變數指南](docs/variables/environment_variable.md)。

`${{ device.serial }}`、`${{ device.product }}` 與 `${{ device.build }}` 可在命令與驗證路徑引用當次裝置資訊。三個 device 欄位都必須是非空且不含未解析模板的字串；product／build 使用 literal 值。操作與限制見 [Runtime Context 指南](docs/variables/runtime_context.md)。

設定載入時會拒絕未知欄位、不合法型別、重複 step／rule 名稱與不存在的 after_step。省略 lifecycle 階段時使用空 steps。完整規則見 [設定驗證指南](docs/variables/configuration_validation.md)。

`configs/demo.yaml` 是特定 macOS Android 工作站範例，使用外部 android-environment／android-cookbook 絕對路徑；需替換路徑並準備 JDK、SDK、ADB 與專用 emulator host。`poetry run make demo` 會建置 APK、操作 emulator，最後停止並刪除指定 AVD；不屬於無裝置入門範例。

比對兩次執行時，先看 `execution_manifest.json` 的 `semantic_fingerprint`。它會保留設定中的固定路徑，將 `${{ run.dir }}` 視為同一個模板。若還要比對 Git 版本、腳本或 APK 內容，請依[手冊](docs/user_manual.md#追蹤執行依賴)宣告 `provenance`。只有完整取得所有宣告項目時才會產生依賴指紋。

開始執行 lifecycle 命令前，Runner 會在 run directory 保存 `execution_manifest.json`，記錄解析後設定、設定雜湊與執行狀態。`COMPLETED` 代表結果已保存，測試是否成功仍須讀取 `result_status` 或 `result.json`。執行或收尾拋出例外時，Runner 會嘗試標記 `FAILED`；先查看 manifest 的 `errors` 與當次日誌。遮罩、指紋與寫入失敗的判讀見 [Execution Manifest](docs/variables/executioin_manifest.md)。

## 執行專案測試

執行所有測試：

```bash
poetry run pytest
```

顯示較完整輸出：

```bash
poetry run pytest -v
```

只執行 retry 相關測試：

```bash
poetry run pytest -m retry
```

只執行 cancellation 標記測試（不等同完整 suite）：

```bash
poetry run pytest -m cancelled
```

只執行 artifact 相關測試：

```bash
poetry run pytest -m artifact
```

測試工具與撰寫方式見 [測試指南](docs/test_guide.md)；覆蓋範圍與驗證紀錄見 [測試矩陣](docs/test_matrix/test_matrix_v1.7.8.md) 與 [完成條件](docs/definition_of_done/definition_of_done_v1.7.8.md)。

## 持續整合

[CI workflow](.github/workflows/ci.yml) 會在 push 至 `main` 或建立以 `main` 為目標的 pull request 時執行。流程在 Ubuntu 以 Python 3.11 至 3.14 執行單元測試，以 3.12 檢查覆蓋率，並以 3.14 執行整合測試與 pre-commit。四項檢查都成功時，PR Quality Gate 才會通過。詳見 [CI 指南](docs/ci/ci.md)。

在本機以目前的 Poetry 環境執行完整 pytest 測試：

```bash
poetry install
poetry run pytest
```

## 限制與後續規劃

目前以單機命令流程為主。Recorder 管理、批次與並行執行、controller／worker 遠端執行仍在規劃中；詳細範圍與進度見 [Roadmap](docs/roadmap.md)。

程序清理與平台限制見 [Process Lifecycle](docs/process_lifecycle.md)。執行逾時後的 cleanup 與最終產物驗證可能延長返回時間；自動化整合請讀取報告狀態，`TIMED_OUT` 目前仍會回傳 exit code 0。

維護者提交、發佈與操作手動文件更新 workflow 時，請參閱 [提交與發佈檢查清單](CommitManual.md)。

## 文件

| 文件 | 用途 |
| --- | --- |
| [快速開始](#快速開始) | 建立第一個設定並查看結果 |
| [CHANGELOG](CHANGELOG.md) | 歷史變更與版本差異 |
| [使用手冊](docs/user_manual.md) | 操作步驟、設定欄位、範例與結果判讀 |
| [靜態變數指南](docs/variables/static_variable_substitution.md) | 引用語法、解析順序、整合與錯誤行為 |
| [Secret Management](docs/variables/secret_management.md) | 密鑰來源、日誌遮罩與保護範圍 |
| [環境變數指南](docs/variables/environment_variable.md) | Host 變數、快照、失敗時機與欄位限制 |
| [設定驗證](docs/variables/configuration_validation.md) | 結構、跨欄位規則、錯誤與 API 邊界 |
| [Runtime Context](docs/variables/runtime_context.md) | 裝置引用、綁定順序與相容性限制 |
| [Roadmap](docs/roadmap.md) | 後續功能與版本規劃 |
| [Process Lifecycle](docs/process_lifecycle.md) | 程序清理行為與限制 |
| [Cancellation-Aware Cleanup](docs/cancellation_aware_cleanup.md) | v1.6.3 cleanup scope、逾時、partial artifacts 與報告優先順序 |
| [提交檢查清單](CommitManual.md) | 提交、發佈與文件維護流程 |
| [架構 v1.7.8](docs/architecture/architecture_v1.7.8.md) | 密鑰解析、子程序環境、遮罩與寫入順序 |
| [測試指南](docs/test_guide.md) | Pytest 工具、fixture、Mock 與各版用法 |
| [測試矩陣 v1.7.8](docs/test_matrix/test_matrix_v1.7.8.md) | 功能對應的測試與覆蓋限制 |
| [驗收條件 v1.7.8](docs/acceptance_criteria/acceptance_criteria_v1.7.8.md) | 可觀察的預期行為 |
| [完成條件 v1.7.8](docs/definition_of_done/definition_of_done_v1.7.8.md) | 驗證紀錄與待完成的發佈項目 |

`docs/` 內的舊版文件保留當時的設計與介面，使用時請確認版本。
