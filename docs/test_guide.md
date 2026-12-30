# Pytest 測試指南

本文件說明 Device Test Runner 測試使用的 pytest 工具、fixture 與模擬方式。先從用法大綱找到需要的工具，再看各版本的實際案例。測試覆蓋哪些需求、重要修正與驗證結果，仍記錄在各版 [test matrix](test_matrix/)。

## 閱讀大綱

1. [工具與用法](#tools)：fixture、函式、decorator、Mock／Fake 與執行指令。
2. [Fixture 與輔助腳本](#fixtures)：區分 pytest 提供的資源與測試自行啟動的腳本。
3. [常用寫法](#usage)：共用語法與執行方式。
4. [版本索引](#versions)：對照各版實際使用方式與來源。

<a id="tools"></a>

v1.7.0 的型別保留、模板測試資料與 JSON 字串解析見 [對應案例](#v1-7-0)。

v1.6.3 的 token 身分比較、Bash fixture 與 AST 檢查見 [對應案例](#v1-6-3)。

v1.7.2 的一次綁定、負向例外與真實 subprocess 案例見 [對應案例](#v1-7-2)。

v1.7.4 的雜湊與落盤快照見 [Execution Manifest](#v1-7-4)。v1.7.5 的寫入失敗注入、例外群組與實際 watchdog 見 [Safe Finalization](#v1-7-5)。

跨目錄比較見[語意指紋](#v1-7-6)，暫存 Git 工作樹、PATH 與寫入順序見[執行依賴](#v1-7-7)。

## 工具與用法

下表提供閱讀入口，不表示每一版都使用全部工具。版本細節見後面的案例；教學範例不算新增測試。

| 工具／寫法 | 類型 | 用途 | 本專案的閱讀入口 |
| --- | --- | --- | --- |
| `assert` | Python 語法 | 比較實際與預期結果；pytest 顯示失敗位置與差異 | [v1.0.0](#v1-0-0) 起的案例 |
| `tmp_path` | Pytest 內建 fixture | 提供每個案例自己的暫存目錄 | [v1.0.0](#v1-0-0) |
| `monkeypatch`、`setattr()` | 內建 fixture 與方法 | 暫時替換函式／屬性，結束後還原 | [v1.2.0](#v1-2-0) |
| `unittest.mock.Mock` | Python 標準函式庫 | 建立可設定結果與記錄呼叫的假物件；不是 pytest fixture | [v1.2.0](#v1-2-0) |
| Fake／測試 helper | 專案自訂類別或函式 | 用簡單實作模擬依賴，或準備共用資料 | [v1.6.1](#v1-6-1) 的 FakeProcess |
| `@pytest.mark.parametrize` | Decorator | 同一段測試用不同資料執行 | [v1.0.0](#v1-0-0) |
| `capsys`、`readouterr()` | 內建 fixture 與方法 | 擷取 console 的 stdout／stderr | [v1.3.5](#v1-3-5) |
| `pytest.raises()` | 例外檢查工具 | 驗證操作拋出指定例外 | [v1.2.0](#v1-2-0)；[v1.6.1](#v1-6-1) 的 KeyboardInterrupt |
| `shlex.quote()`、`repr()` | 標準函式庫／內建函式 | 分別處理 shell 參數與 Python 字串常值 | [v1.6.2 命令引用](#v1-6-2-command-quoting) |
| `hashlib.sha256()`、明確 JSON bytes | 標準函式庫與測試 oracle | 獨立計算預期 canonical digest | [v1.7.4](#v1-7-4) |
| `pytest.raises(ExceptionGroup)`、`dataclasses.replace()` | pytest 與標準函式庫 | 檢查多個原始例外，為 watchdog 測試替換巢狀設定 | [v1.7.5](#v1-7-5) |
| `monkeypatch.chdir`、`setenv`、`subprocess.run` | pytest 與標準函式庫 | 隔離相對路徑、替換 PATH 與建立 Git 提交 | [v1.7.7](#v1-7-7) |
| `capsys`、`monkeypatch`、`threading.Timer` | pytest fixture 與標準函式庫 | 檢查遮罩、注入錯誤與觸發取消 | [v1.7.8](#v1-7-8) |
| 模擬時鐘 | 測試技巧 | 由測試推進時間，不必真的等待 | [v1.6.0](#v1-6-0) |
| `pytest.approx()` | 比較工具 | 容許浮點數計算的小誤差 | [v1.6.0](#v1-6-0) |
| `@pytest.mark.retry` 等 | 自訂 marker | 將測試分類，方便選擇執行 | [v1.5.0](#v1-5-0) |
| `-m`、`-k`、`檔案::函式` | 執行選項 | 分別依 marker、名稱或指定函式選擇測試 | 各版本的「執行與定位案例」 |
| `-q`、`-v` | 輸出選項 | 顯示精簡結果或逐一列出案例 | 各版本的執行範例 |

本版新增案例也使用 `json.loads` 讀取落盤報告，以及 `time.monotonic` 搭配有上限的輪詢；兩者是標準函式庫，不是 pytest fixture。見 [v1.6.2](#v1-6-2)。

<a id="fixtures"></a>

## Fixture 與輔助腳本

Pytest fixture 是 pytest 準備後交給測試的資源。測試參數中的 `tmp_path`、`monkeypatch` 與 `capsys` 都是內建 fixture；不需要自己宣告 `@pytest.fixture`。

`@pytest.fixture` 用來定義自訂 fixture。目前 executor、reporter 等測試使用此 decorator 準備輸入與預期資料。一般 helper 函式需要由程式呼叫，不會因為名稱有 mock 就自動注入測試。

`tests/fixtures/` 則是專案放置輔助腳本的資料夾。v1.6.1 的 `process_tree.py` 與 `retry_process.py` 由 subprocess 執行，並不是 pytest 自動注入的 fixture。詳細流程見 [v1.6.1](#v1-6-1)。

<a id="usage"></a>

## 常用寫法

以下是語法示例，不是新增的專案測試。各版實際案例見後面的版本章節。

### 暫存目錄與參數化

Pytest 依參數名稱提供 `tmp_path`。`tmp_path: Path` 的型別標註只幫助閱讀，不負責提供資源。

```python
def test_write_output(tmp_path):
    output_file = tmp_path / "output.txt"
    output_file.write_text("done", encoding="utf-8")
    assert output_file.read_text(encoding="utf-8") == "done"
```

`parametrize` 每列資料執行一次案例。資料參數不是內建 fixture；函式數也不一定等於案例數。

```python
import pytest

@pytest.mark.parametrize(
    argnames="exit_code, expected_success",
    argvalues=[(0, True), (1, False)],
)
def test_exit_code_example(exit_code, expected_success):
    assert (exit_code == 0) is expected_success
```

### 替換函式與模擬依賴

`monkeypatch` 是 fixture，`setattr()` 是它的方法。替換的是程式查找函式的位置，測試結束後會自動還原。

```python
monkeypatch.setattr(module_object, "function_name", fake_function)
monkeypatch.setattr("package.module.function_name", fake_function)
```

以上名稱需換成實際物件或路徑。假函式必須接受正式呼叫使用的參數。

Mock 建立可設定回傳值、例外與呼叫紀錄的假物件；monkeypatch 將程式使用的位置換成它。也可以用一般函式、簡單類別與 list，像 v1.6.1 的 `FakeProcess`。

若替換函式先記錄物件，再呼叫原本函式，測試仍會執行真實操作。因此使用 monkeypatch 不等於完全模擬 OS 行為。

### 輸出、例外與時間

| 工具 | 寫法與檢查方式 |
| --- | --- |
| `capsys` | `captured = capsys.readouterr()` 後檢查 `captured.out`／`captured.err`；log 檔案另以 `read_text()` 驗證 |
| `pytest.raises` | `with pytest.raises(ExpectedError):` 的區塊必須拋出指定例外，沒有拋出就失敗 |
| 模擬 sleep | 假函式記錄等待秒數，不真的睡眠；適合檢查單次等待請求 |
| 模擬時鐘 | 同時替換 sleep 與 clock，讓假 sleep 推進時間，clock 回傳新值；適合 deadline／polling 測試 |
| `pytest.approx` | 比較浮點值是否足夠接近，避免把多次 0.1 秒累加的精度誤差當成失敗 |

### 選擇測試與閱讀結果

在對應版本的 checkout、已安裝依賴的環境執行：

```bash
python -m pytest -q
python -m pytest path/to/test_file.py::test_function -v
python -m pytest -m retry -v
python -m pytest -k timeout -v
```

第二行的路徑與函式需換成實際案例。`-m` 依 marker 分類篩選，`-k` 依名稱等關鍵字篩選，`-q` 精簡輸出，`-v` 列出各案例。指定參數化函式時，會執行其所有資料列。

不是每個 retry 測試都有 `retry` marker。完整功能驗證應依 test matrix 選擇相關檔案或跑完整 suite。

<a id="versions"></a>

## 版本索引

舊版依對應 Git tag 的測試說明；開發中版本依該節記錄的 source 基準。路徑或介面可能隨版本改變，請勿直接用目前程式推論舊版行為。本次搬移文件沒有重新執行歷史測試。

| 版本 | 閱讀重點 | 測試覆蓋與證據 |
| --- | --- | --- |
| [v1.7.7](#v1-7-7) | Execution Provenance | [Test matrix](test_matrix/test_matrix_v1.7.7.md) |
| [v1.7.8](#v1-7-8) | Secret Management | [Test matrix](test_matrix/test_matrix_v1.7.8.md) |
| [v1.7.6](#v1-7-6) | Semantic Fingerprint | [Contract](variables/semantic_fingerprint.md) |
| [v1.7.5](#v1-7-5) | Failure injection, exception groups and local watchdog cleanup | [Test matrix](test_matrix/test_matrix_v1.7.5.md) |
| [v1.7.4](#v1-7-4) | Canonical digest oracle, real subprocess snapshot checks and atomic overwrite | [Test matrix](test_matrix/test_matrix_v1.7.4.md) |
| [v1.7.3](#v1-7-3) | Schema mutations, Cartesian parameterization, error aggregation and loader integration | [Test matrix](test_matrix/test_matrix_v1.7.3.md) |
| [v1.7.2](#v1-7-2) | 一次綁定、parametrize 無效 serial、monkeypatch 快照與 subprocess context | [Test matrix](test_matrix/test_matrix_v1.7.2.md) |
| [v1.7.1](#v1-7-1) | monkeypatch host 隔離、明確 environ mapping、快照斷言、執行前失敗與 JSON metadata | [Test matrix](test_matrix/test_matrix_v1.7.1.md) |
| [v1.7.0](#v1-7-0) | Scalar 型別斷言、參數化、真實 YAML／subprocess／CSV／JSON、不可變 config | [Test matrix](test_matrix/test_matrix_v1.7.0.md) |
| [v1.6.3](#v1-6-3) | Cleanup token 身分、真實 subprocess、partial CSV、docstring AST 比較 | [Test matrix](test_matrix/test_matrix_v1.6.3.md) |
| [v1.6.2](#v1-6-2) | Watchdog、設定邊界、JSON attempt history、orphan process | [Test matrix](test_matrix/test_matrix_v1.6.2.md) |
| [v1.0.0](#v1-0-0) | tmp_path、參數化與基本斷言 | [Test matrix](test_matrix/test_matrix_v1.0.0.md) |
| [v1.1.0](#v1-1-0) | 模型更名後的案例與參數化 | [Test matrix](test_matrix/test_matrix_v1.1.0.md) |
| [v1.2.0](#v1-2-0) | monkeypatch.setattr、Mock、TimeoutExpired | [Test matrix](test_matrix/test_matrix_v1.2.0.md) |
| [v1.3.0](#v1-3-0) | Lifecycle 與 artifact 測試的準備資料 | [Test matrix](test_matrix/test_matrix_v1.3.0.md) |
| [v1.3.5](#v1-3-5) | capsys 與輸出串流測試 | [Test matrix](test_matrix/test_matrix_v1.3.5.md) |
| [v1.4.0](#v1-4-0) | Artifact validation 的檔案隔離 | [Test matrix](test_matrix/test_matrix_v1.4.0.md) |
| [v1.4.1](#v1-4-1) | CSV／JSON 驗證案例與既有 pytest 工具 | [Test matrix](test_matrix/test_matrix_v1.4.1.md) |
| [v1.5.0](#v1-5-0) | Retry marker、pytest.raises 與替換 sleep | [Test matrix](test_matrix/test_matrix_v1.5.0.md) |
| [v1.5.1](#v1-5-1) | Artifact-aware retry 的分類與案例路徑 | [Test matrix](test_matrix/test_matrix_v1.5.1.md) |
| [v1.5.2](#v1-5-2) | Failure classification 的測試用法 | [Test matrix](test_matrix/test_matrix_v1.5.2.md) |
| [v1.5.3](#v1-5-3) | Selective retry 與設定錯誤測試 | [Test matrix](test_matrix/test_matrix_v1.5.3.md) |
| [v1.6.0](#v1-6-0) | 模擬時鐘、pytest.approx 與取消測試 | [Test matrix](test_matrix/test_matrix_v1.6.0.md) |
| [v1.6.1](#v1-6-1) | Process fixture 腳本、FakeProcess、四組參數與 SIGINT | [Test matrix](test_matrix/test_matrix_v1.6.1.md) |


<a id="v1-0-0"></a>

## v1.0.0

依據 Git tag `v1.0.0`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.0.0.md)。

本版沿用暫存目錄與參數化，使用方式見上方「常用寫法」。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_config_loader.py::test_config_loader_loads_yaml` | tmp_path |
| `tests/test_runner.py::test_runner_runs_single_scenario` | 參數化／測試資料準備 |

<a id="v1-1-0"></a>

## v1.1.0

依據 Git tag `v1.1.0`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.1.0.md)。

本版沿用暫存目錄與參數化，使用方式見上方「常用寫法」。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_contract_config_yaml.py::test_config_yaml_contract` | tmp_path |
| `tests/test_command_executor.py::test_command_step_executor_success` | 參數化／測試資料準備 |

<a id="v1-2-0"></a>

## v1.2.0

依據 Git tag `v1.2.0`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.2.0.md)。

本版 executor 測試使用 `monkeypatch.setattr(subprocess, "run", ...)`，替換 `subprocess.run`。成功案例回傳準備好的 `CompletedProcess`；逾時案例由假函式拋出 `TimeoutExpired`，不用真的等命令逾時。

本版 timeout 測試預期 `subprocess.TimeoutExpired` 往外拋。後續版本改成回傳失敗結果，因此不要把這個舊版預期直接套到新版 executor。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_config_loader.py::test_config_loader_loads_device_test_config` | tmp_path |
| `tests/test_executor.py::test_subprocess_executor_passes_timeout_to_subprocess` | monkeypatch、Mock |
| `tests/test_executor.py::test_subprocess_executor_return_success` | 參數化／測試資料準備 |
| `tests/test_executor.py::test_subprocess_executor_raised_timeout_error` | 參數化／測試資料準備 |

<a id="v1-3-0"></a>

## v1.3.0

依據 Git tag `v1.3.0`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.3.0.md)。

本版 executor 測試使用 `monkeypatch.setattr(subprocess, "run", ...)`，替換 `subprocess.run`。成功案例回傳準備好的 `CompletedProcess`；逾時案例由假函式拋出 `TimeoutExpired`，不用真的等命令逾時。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_artifact.py::test_save_step_output` | 參數化／測試資料準備 |
| `tests/test_executor.py::test_subprocess_executor_passes_timeout_to_subprocess` | monkeypatch、Mock |

<a id="v1-3-5"></a>

## v1.3.5

依據 Git tag `v1.3.5`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.3.5.md)。

本版 executor 測試替換 `subprocess.Popen`，用假 process 與串流模擬命令結果。這能檢查 executor 如何使用 subprocess，但不能證明 OS 真的建立或停止了程序。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_artifact.py::test_save_log_writer_step_stdout_and_stderr` | 參數化／測試資料準備 |
| `tests/test_executor.py::test_subprocess_executor_passes_timeout_to_subprocess` | monkeypatch、Mock |
| `tests/test_console_output.py::test_writer_displays_stdout_on_console` | tmp_path、capsys、parametrize |

<a id="v1-4-0"></a>

## v1.4.0

依據 Git tag `v1.4.0`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.4.0.md)。

本版 executor 測試替換 `subprocess.Popen`，用假 process 與串流模擬命令結果。這能檢查 executor 如何使用 subprocess，但不能證明 OS 真的建立或停止了程序。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_artifact.py::test_save_log_writer_step_stdout_and_stderr` | 參數化／測試資料準備 |
| `tests/test_executor.py::test_subprocess_executor_passes_timeout_to_subprocess` | monkeypatch、Mock |
| `tests/test_console_output.py::test_writer_displays_stdout_on_console` | tmp_path、capsys、parametrize |

<a id="v1-4-1"></a>

## v1.4.1

依據 Git tag `v1.4.1`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.4.1.md)。

本版 executor 測試替換 `subprocess.Popen`，用假 process 與串流模擬命令結果。這能檢查 executor 如何使用 subprocess，但不能證明 OS 真的建立或停止了程序。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_artifact.py::test_save_log_writer_step_stdout_and_stderr` | 參數化／測試資料準備 |
| `tests/test_executor.py::test_subprocess_executor_passes_timeout_to_subprocess` | monkeypatch、Mock |
| `tests/test_console_output.py::test_writer_displays_stdout_on_console` | tmp_path、capsys、parametrize |

<a id="v1-5-0"></a>

## v1.5.0

依據 Git tag `v1.5.0`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.5.0.md)。

本版 executor 測試替換 `subprocess.Popen`，用假 process 與串流模擬命令結果。這能檢查 executor 如何使用 subprocess，但不能證明 OS 真的建立或停止了程序。

測試把 `runner.runner.time.sleep` 換成 `fake_sleep(seconds)`，假函式只把秒數放進 list。最後檢查 `sleep_calls == [2]`，證明 runner 要求等待兩秒，而不需要真的暫停兩秒。這是該版本的單次 sleep 實作；後續 polling 版本的斷言不同。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_artifact.py::test_save_log_writer_step_stdout_and_stderr` | 參數化／測試資料準備 |
| `tests/test_executor.py::test_subprocess_executor_passes_timeout_to_subprocess` | monkeypatch、Mock |
| `tests/test_console_output.py::test_writer_displays_stdout_on_console` | tmp_path、capsys、parametrize |
| `tests/test_config_loader.py::test_retry_max_attempts_must_be_positive` | pytest.raises |
| `tests/test_runner.py::test_retry_waits_between_attempts` | monkeypatch 替換 sleep |

自訂 marker：`test_lifecycle`, `artifact`, `retry`。

<a id="v1-5-1"></a>

## v1.5.1

依據 Git tag `v1.5.1`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.5.1.md)。

本版 executor 測試替換 `subprocess.Popen`，用假 process 與串流模擬命令結果。這能檢查 executor 如何使用 subprocess，但不能證明 OS 真的建立或停止了程序。

測試把 `runner.runner.time.sleep` 換成 `fake_sleep(seconds)`，假函式只把秒數放進 list。最後檢查 `sleep_calls == [2]`，證明 runner 要求等待兩秒，而不需要真的暫停兩秒。這是該版本的單次 sleep 實作；後續 polling 版本的斷言不同。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_integration/test_integration.py::test_yaml_to_result_json` | tmp_path |
| `tests/test_unit/test_executor.py::test_subprocess_executor_passes_timeout_to_subprocess` | monkeypatch、Mock |
| `tests/test_unit/test_console_output.py::test_writer_displays_stdout_on_console` | tmp_path、capsys、parametrize |
| `tests/test_unit/test_artifact.py::test_save_log_writer_step_stdout_and_stderr` | 參數化／測試資料準備 |
| `tests/test_unit/test_config_loader.py::test_retry_max_attempts_must_be_positive` | pytest.raises |
| `tests/test_unit/test_runner.py::test_retry_waits_between_attempts` | monkeypatch 替換 sleep |

自訂 marker：`test_lifecycle`, `artifact`, `retry`。

<a id="v1-5-2"></a>

## v1.5.2

依據 Git tag `v1.5.2`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.5.2.md)。

本版 executor 測試替換 `subprocess.Popen`，用假 process 與串流模擬命令結果。這能檢查 executor 如何使用 subprocess，但不能證明 OS 真的建立或停止了程序。

測試把 `runner.runner.time.sleep` 換成 `fake_sleep(seconds)`，假函式只把秒數放進 list。最後檢查 `sleep_calls == [2]`，證明 runner 要求等待兩秒，而不需要真的暫停兩秒。這是該版本的單次 sleep 實作；後續 polling 版本的斷言不同。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_integration/test_integration.py::test_yaml_to_result_json` | tmp_path |
| `tests/test_unit/test_executor.py::test_subprocess_executor_passes_timeout_to_subprocess` | monkeypatch、Mock |
| `tests/test_unit/test_console_output.py::test_writer_displays_stdout_on_console` | tmp_path、capsys、parametrize |
| `tests/test_unit/test_artifact.py::test_save_log_writer_step_stdout_and_stderr` | 參數化／測試資料準備 |
| `tests/test_unit/test_config_loader.py::test_retry_max_attempts_must_be_positive` | pytest.raises |
| `tests/test_unit/test_runner.py::test_retry_waits_between_attempts` | monkeypatch 替換 sleep |

自訂 marker：`test_lifecycle`, `artifact`, `retry`。

<a id="v1-5-3"></a>

## v1.5.3

依據 Git tag `v1.5.3`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.5.3.md)。

本版 executor 測試替換 `subprocess.Popen`，用假 process 與串流模擬命令結果。這能檢查 executor 如何使用 subprocess，但不能證明 OS 真的建立或停止了程序。

測試把 `runner.runner.time.sleep` 換成 `fake_sleep(seconds)`，假函式只把秒數放進 list。最後檢查 `sleep_calls == [2]`，證明 runner 要求等待兩秒，而不需要真的暫停兩秒。這是該版本的單次 sleep 實作；後續 polling 版本的斷言不同。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_integration/test_integration.py::test_yaml_to_result_json` | tmp_path |
| `tests/test_unit/test_executor.py::test_subprocess_executor_passes_timeout_to_subprocess` | monkeypatch、Mock |
| `tests/test_unit/test_console_output.py::test_writer_displays_stdout_on_console` | tmp_path、capsys、parametrize |
| `tests/test_unit/test_artifact.py::test_save_log_writer_step_stdout_and_stderr` | 參數化／測試資料準備 |
| `tests/test_unit/test_config_loader.py::test_retry_max_attempts_must_be_positive` | pytest.raises |
| `tests/test_unit/test_runner.py::test_retry_waits_between_attempts` | monkeypatch 替換 sleep |

自訂 marker：`test_lifecycle`, `artifact`, `retry`。

<a id="v1-6-0"></a>

## v1.6.0

依據 Git tag `v1.6.0`；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.6.0.md)。

本版 executor 測試替換 `runner.executor.subprocess.Popen` 與 `time.perf_counter`，模擬程序仍在執行、時間已超過 deadline 的情境。測試不必真的等完整 timeout。

此版 delay 會反覆檢查時間與取消狀態，因此測試同時替換 `time.sleep` 與 `time.monotonic`。模擬的 sleep 只推進測試時間；模擬時鐘回報推進後的值，不必真的等待。只替換 sleep 卻不推進時鐘，可能讓等待迴圈無法按預期結束。

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_integration/test_integration.py::test_yaml_to_result_json` | tmp_path |
| `tests/test_unit/test_executor.py::test_subprocess_executor_polls_completed_subprocess` | monkeypatch、Mock |
| `tests/test_unit/test_console_output.py::test_writer_displays_stdout_on_console` | tmp_path、capsys、parametrize |
| `tests/test_unit/test_artifact.py::test_save_log_writer_step_stdout_and_stderr` | 參數化／測試資料準備 |
| `tests/test_unit/test_cancellation.py::test_raise_if_cancelled_raises_after_cancel` | pytest.raises |
| `tests/test_unit/test_runner.py::test_retry_waits_between_attempts` | 模擬時鐘與 `pytest.approx` |

自訂 marker：`cancelled`, `test_lifecycle`, `artifact`, `retry`。

<a id="v1-6-1"></a>

## v1.6.1

依據 v1.6.1 工作版本；覆蓋範圍見 [Test matrix](test_matrix/test_matrix_v1.6.1.md)。

本版 executor 測試替換 `runner.executor.subprocess.Popen` 與 `time.perf_counter`，模擬程序仍在執行、時間已超過 deadline 的情境。測試不必真的等完整 timeout。

`test_second_sigint_raises_keyboard_interrupt` 使用 `pytest.raises(KeyboardInterrupt)` 驗證第二次 SIGINT handler 呼叫。這是直接呼叫函式，沒有真的向 pytest 發送 Ctrl+C。

此版 delay 會反覆檢查時間與取消狀態，因此測試同時替換 `time.sleep` 與 `time.monotonic`。模擬的 sleep 只推進測試時間；模擬時鐘回報推進後的值，不必真的等待。只替換 sleep 卻不推進時鐘，可能讓等待迴圈無法按預期結束。

`test_executor_cleans_entire_tree_and_drains_readers` 的四列參數是 timeout/cancel × default/ignore。它使用 monkeypatch 包住真正的 `Popen` 與 reader join，先記錄物件，再呼叫原函式；因此仍會啟動真實程序。相對地，`test_group_probe_permission_error_does_not_abort_cleanup` 替換 OS 呼叫並使用 FakeProcess，完全模擬群組探測。**有使用 monkeypatch，不代表整個測試都是假的。**

| 實際案例 | 使用方式 |
| --- | --- |
| `tests/test_integration/test_integration.py::test_yaml_to_result_json` | tmp_path |
| `tests/test_integration/test_integration_cancellation.py::test_executor_cleans_entire_tree_and_drains_readers` | tmp_path、monkeypatch、四列參數化資料 |
| `tests/test_unit/test_console_output.py::test_writer_displays_stdout_on_console` | tmp_path、capsys、parametrize |
| `tests/test_unit/test_cancellation.py::test_raise_if_cancelled_raises_after_cancel` | pytest.raises |
| `tests/test_unit/test_runner.py::test_retry_waits_between_attempts` | 模擬時鐘與 `pytest.approx` |

自訂 marker：`cancelled`, `test_lifecycle`, `artifact`, `retry`。

<a id="v1-6-2"></a>

## v1.6.2 — Run-level Timeout

基準為 `eea8507` 加工作目錄修正，對照 v1.6.1 tag。本節不重述舊版測試結果。

- `test_config_loader.py` 使用 tmp_path 寫入省略 timeout 的 YAML，走完整 loader；參數化 NaN、±Infinity、零、負數與 bool 則直接測試 timeout parser。parser 測試不能證明所有 YAML 型別轉換。
- `test_run_timeout.py` 使用真實 thread、短 deadline 與最長兩秒輪詢，在 finally stop watchdog；不斷言精確排程時間。Stop 測試確認 join 完成與 token 未取消，未另等原期限。
- `test_run_status.py` 以 tuple 參數列驗證狀態優先順序；set 無序，不適合表示 reason／expected 的配對。
- `test_run_timeout_between_steps_stops_next_step` 使用專案自訂 fake executor 注入 RUN_TIMEOUT。它驗證 stage routing，不證明真實多步累計時間。
- `long_running.py` 與 `orphan_process.py` 是 subprocess 輔助腳本，不是 pytest fixtures。Fixture 路徑從巢狀測試檔的 `parents[2]` 找到專案根目錄。
- Runner integration tests 讀取 `result.json`，比對取消原因、狀態、attempt 數量與 flags；retry delay 情境保留 PROCESS_ERROR。這比僅檢查記憶體結果多驗證了序列化邊界，但仍未涵蓋 CLI exit code。
- Orphan test 先等待 direct child 結束，確認 descendant 仍活著，再呼叫 terminator；finally 防禦性清理測試程序。這只驗證同一 process group。

<a id="v1-6-2-command-quoting"></a>

### 組合 shell 命令：shlex.quote 與 repr

`test_integration_runner_timeout.py` 的 cleanup command 會經過兩層解析：先由 POSIX shell 拆解命令，再由 `python -c` 執行 Python 程式碼。因此，shell 參數與 Python 字串常值需要分別處理。

| 寫法 | 輸出用途 | 本次測試中的位置 |
| --- | --- | --- |
| `str(path)` | 將 Path 轉為路徑文字；不加引號或跳脫 | 傳給 quote 或 repr 前 |
| `shlex.quote(text)` | 將文字表示成一個 POSIX shell 參數 | Python executable、fixture 路徑、完整 `-c` 程式碼 |
| `repr(text)` | 將字串表示成可放入 Python 原始碼的字串常值，含引號與必要跳脫 | `Path(...)` 的參數 |

這些是 Python 標準函式庫／內建函式，不是 pytest 工具。`sys.executable` 指向目前執行測試的 Python，可讓 subprocess 使用同一個虛擬環境。

#### 1. shlex.quote：保留一個 shell 參數

```python
import shlex

fixture_path = "/tmp/test project/long_running.py"
quoted = shlex.quote(fixture_path)

assert quoted == "'/tmp/test project/long_running.py'"
assert shlex.split(quoted) == [fixture_path]
```

路徑包含空白時，直接拼接會被 shell 拆成多個參數。`quote()` 讓它保留為一個參數，也處理單引號、`$` 等 shell 特殊字元。它不一定每次都加引號：沒有特殊字元的字串可能原樣返回。

測試中的用法是分別引用每個參數，再組成命令：

```python
python = shlex.quote(sys.executable)
fixture = shlex.quote(str(fixture_script))
command = f"{python} {fixture}"
```

此片段接續測試中的 import 與 `fixture_script` 定義。不要對整條 `python fixture.py` 命令只呼叫一次 quote，否則 shell 會將整條文字視為單一參數。

#### 2. repr：產生 Python 字串常值

```python
import ast

path_text = "/tmp/test project/Andrew's cleanup.txt"
marker_path = repr(path_text)

assert ast.literal_eval(marker_path) == path_text
```

`repr()` 在這裡接收的是字串，因此結果可以嵌入 Python 程式碼。例如 `f"Path({marker_path})"` 會產生帶有正確引號的 `Path(...)` 呼叫。直接用 `str(marker)` 插入會缺少字串引號；手動包單引號又可能被路徑中的單引號截斷。

`repr()` 不是 shell quoting，不能代替 `shlex.quote()`。一般物件的 repr 也不保證是可執行的 Python 表達式；此技巧限定於本例的 `repr(str(marker))`。`f"{str(marker)!r}"` 是同樣的字串 repr 寫法。

#### 3. 組合兩層引用：完整可執行範例

以下示範與 cleanup 測試相同的組法，使用含空白與單引號的暫存路徑。範例會建立 marker、檢查內容，離開區塊後移除暫存目錄；它是教學範例，不是新增的 pytest 案例。

```python
import shlex
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

with TemporaryDirectory(prefix="runner example ") as directory:
    marker = Path(directory) / "Andrew's cleanup.txt"

    python = shlex.quote(sys.executable)
    marker_path = repr(str(marker))

    code = (
        "from pathlib import Path; "
        f"Path({marker_path}).write_text("
        "'cleanup completed', encoding='utf-8')"
    )
    cleanup_command = f"{python} -c " + shlex.quote(code)

    subprocess.run(cleanup_command, shell=True, check=True)

    assert marker.read_text(encoding="utf-8") == "cleanup completed"
```

處理順序是：`repr(str(marker))` 先保護 Python 程式碼中的路徑常值，再用 `shlex.quote(code)` 將完整程式碼保留成 `-c` 的單一參數。Shell 移除外層引用後，Python 才解析內層字串常值。

本專案 executor 使用 `shell=True`，因此需要 shell quoting。若直接使用 subprocess 的參數清單且不經 shell，則可寫成 `subprocess.run([sys.executable, "-c", code], check=True)`，不要再對清單元素呼叫 `shlex.quote()`；`code` 內嵌路徑仍需要 repr。`shlex.quote()` 適用於 POSIX shell，不應視為 Windows cmd.exe 或 PowerShell 的 quoting 方法。

現有 integration tests 驗證 cleanup marker 與報告結果，沒有專門參數化所有特殊字元路徑；本節範例也不代表該覆蓋已加入測試矩陣。

### 執行與定位案例

以下是可重跑的命令，實際觀察結果另見 [完成條件](definition_of_done/definition_of_done_v1.6.2.md)。

```bash
.venv/bin/python -m pytest -q
.venv/bin/python -m pytest tests/test_unit/test_run_timeout.py tests/test_unit/test_run_status.py -q
.venv/bin/python -m pytest tests/test_integration/test_integration_runner_timeout.py -q
```

AI 協作新增與修正案例、原始缺口及驗證限制集中於 [v1.6.2 matrix](test_matrix/test_matrix_v1.6.2.md)。本次文件補充以 AST 移除 docstring 後比較，確認可執行測試行為不變。

<a id="v1-6-3"></a>

## v1.6.3 — Cancellation-Aware Cleanup

[測試矩陣](test_matrix/test_matrix_v1.6.3.md) 記錄需求對應；[完成條件](definition_of_done/definition_of_done_v1.6.3.md) 記錄本次命令與觀察結果。

### Token 身分與真實程序

`test_teardown_uses_independent_cancellation_scope` 使用專案 MockTokenRecordingExecutor，透過 `is` 比較 token 身分，確認 scenario 使用 run token，兩個 cleanup stages 共用另一個 token。這是 mock 路由證據。

`test_cleanup_timeout_cancels_teardown` 與 partial CSV 案例使用 SubprocessExecutor 和 ProcessTerminator，會啟動真實 Bash 程序，即使放在 test_unit 目錄也不是純模擬。tmp_path 隔離輸出；next() 按 step/artifact name 找結果，不依賴固定索引。

### 指令與斷言的有效性

`bash -c 'sleep 60'` 的 `-c` 表示執行命令字串；`bash 'sleep 60'` 會讀取同名腳本檔案。指令提前失敗時，attempt 可能為 PROCESS_ERROR，之後 retry delay 取消才讓 step.cancelled 成為 true；step cancellation 不代表第一個 attempt 被中止。

Partial CSV 案例用 printf 寫入 header 和一筆資料，再 sleep，驗證 min_rows=2 的 final ARTIFACT_INVALID。run_timeout_seconds 控制整個 normal scope，因此也斷言 scenario 已啟動且有一次 CANCELLED attempt，避免只檢查 TIMED_OUT 的弱證據。

檔案未出現不能單獨證明命令未啟動：目前 skip 測試的 `touch -c` 不建立不存在的檔案。應在後續功能測試補強有效 marker 或執行紀錄。另一個雙 timeout 測試含未閉合 Bash quote；詳見 matrix 的證據限制。本次文件任務保留其可執行測試行為。

### Watchdog 收尾

`test_cleanup_watchdog_uses_cleanup_timeout_reason` 使用標準函式庫 time.monotonic 和有限輪詢等待真實 thread；finally 中 stop watchdog，避免斷言失敗遺留執行緒。它驗證 reason，沒有涵蓋所有 deadline race。

### 測試收集設定

pytest 優先讀取根目錄的 `pytest.ini`，其中 INI 語法為 `testpaths = tests`。`pyproject.toml` 的 TOML 語法則是 `testpaths = ["tests"]`，兩種格式不能互換。INI 使用方括號寫法時會解析成 `[tests]` 路徑，找不到目錄後發出 PytestConfigWarning，並改從目前目錄遞迴搜尋。

目前 pytest.ini 使用正確目錄，可透過 `.venv/bin/python -m pytest --collect-only -q` 檢查收集結果；完整執行結果見 v1.6.3 完成條件。

### 執行案例

```bash
.venv/bin/python -m pytest tests/test_unit/test_watchdog.py -q
.venv/bin/python -m pytest tests/test_unit/test_runner.py -k 'cleanup or partial_artifacts' -q
.venv/bin/python -m pytest -q
```

Given／When／Then docstring 說明測試實際前提、操作與斷言。補說明時以移除 docstring 的 AST 比較確認行為不變；不能用增加說明取代增加測試證據。

<a id="v1-7-0"></a>

## v1.7.0 — Static Variable Substitution

來源為 `194faf3` 與本次工作目錄；[測試矩陣](test_matrix/test_matrix_v1.7.0.md) 記錄需求及邊界，[完成條件](definition_of_done/definition_of_done_v1.7.0.md) 記錄實際命令結果。

### 型別保留與參數化

`tests/test_unit/test_variables.py` 使用 `resolver` fixture 與 `tmp_path` 建立隔離的解析器。`test_timeout_accepts_positive_numbers` 以三個參數同時檢查 literal 與完整引用，除了值相等，也檢查 `type(result) is type(value)`。只檢查 `==` 無法區分 1、1.0 與 True。無效 timeout 以十二個參數搭配 `pytest.raises(VariableResolutionError)`，覆蓋非正值、非有限值與非數字型別。

測試內宣告的 frozen dataclasses 是專案測試替身；解析器依 class name 選擇允許欄位，因此可用它們測試 replace 與原始 command 不變。它們不等於完整 production models，真正 models 的串接由整合測試驗證。

### 真實 YAML 與 subprocess

`tests/test_integration/test_integration_static_variables.py` 的 `write_yaml()` 是測試輔助函式，不是 pytest fixture。它使用 `yaml.safe_dump()` 寫入 YAML，以 `sys.executable` 與 `shlex.quote()` 組出命令，實際啟動 Python subprocess，寫入 CSV，再驗證結果 JSON。

模板參數使用一般字串：

```python
command = (
    f"{shlex.quote(sys.executable)} -c {shlex.quote(script)}"
    " '${{ vars.output_name }}' '${{ vars.repeat }}'"
)
```

若第二段使用 f-string，`{{` 和 `}}` 會被吃成單層大括號。開頭空白分隔 script 和第一個參數，避免 shell 將兩段合併。這是測試資料修正，不是 resolver 允許單層大括號的新語法。

JSON 報告以 `json.loads(path.read_text())` 解析；`json.load()` 接受 file object，不能直接接收字串。`test_yaml_to_subprocess_artifact_and_json_report` 同時斷言 CSV 行數、step success、validation、PASSED report，以及原始 command/path 未被修改。`test_two_runs_resolve_distinct_run_dirs` 重用原始 config，檢查各 run 產物；沒有驗證 concurrent directory creation。

### 錯誤與測試說明

無效模板的三列參數檢查 command、timeout 和 path，斷言例外以及沒有 CSV／result.json。這些斷言不是 executor/watchdog 呼叫次數的直接監測，解析先於啟動的順序仍需核對 source。

本次為 16 個變數測試函式補上具體 Given／When／Then。移除 docstring 後與 staged baseline 比較 AST，兩個檔案的 executable statements 相同。四個既有報告版本斷言另行同步為 1.7.0，屬於版本核對修改。

```bash
python -m pytest -q tests/test_unit/test_variables.py tests/test_integration/test_integration_static_variables.py
```


<a id="v1-7-1"></a>

## v1.7.1 — Host Environment References

來源為 `c1d457c`；[測試矩陣](test_matrix/test_matrix_v1.7.1.md) 記錄測試斷言、修正歷史與邊界，[完成條件](definition_of_done/definition_of_done_v1.7.1.md) 記錄本次實際結果。

`tests/test_unit/test_env_variables.py` 使用 pytest 的 monkeypatch.setenv／delenv 隔離 host 值，fixture 結束後由 pytest 還原。缺少變數測試用 raising=False，避免原環境沒有該值時準備階段就失敗。空值與 timeout 案例直接傳 environ mapping，明確控制輸入。Snapshot 案例先建 resolver 再改 host，驗證既有 resolver 仍回傳 before；不代表 subprocess 也使用同一份快照。

invalid_env_expression 使用 parametrize 測試三種不合法引用，pytest.raises 檢查錯誤；numeric timeout 案例另核對 message。整合測試沿用 write_yaml 輔助函式與 tmp_path，使用真實 executor 生成 CSV，json.loads 解析 report text，核對 metadata.device_serial。Missing-env 案例檢查已存在的 artifact parent 沒有 run entries；這不等同於直接斷言 executor 或 watchdog 未被呼叫。

本次文件工作為七個 unit 與兩個 integration 測試補上 Given／When／Then，不修改 executable AST；不依作者風格推斷既有測試是否由 AI 撰寫。既有函式 test_environment_is_snapshpt 保留原拼字。

```bash
poetry run pytest -q tests/test_unit/test_env_variables.py tests/test_integration/test_integration_static_variables.py
poetry run pytest tests/test_unit --cov=runner --cov-report=term-missing
```

Pytest 設定目前集中在 pyproject.toml：testpaths、strict markers/config、branch coverage 與 fail_under=80。make test_cov 只執行 unit tests；coverage CI 也是 unit scope。CI 設定不代表本次已觀察到遠端 job 通過。

<a id="v1-7-2"></a>

## v1.7.2 — Device Runtime Context

來源：`940fe66` 產品實作、`2aeb559` 測試、`278e012` 文件草稿。覆蓋範圍見 [測試矩陣](test_matrix/test_matrix_v1.7.2.md)。本次只補測試 docstring，不改斷言或執行內容；沒有證據可判定原始測試作者是否為 AI。

`tests/test_unit/test_runtime_context.py` 直接使用 resolver 與真實 DeviceInfo。`test_context_cannot_be_rebound` 先 bind，再用 `pytest.raises(..., match="already bound")` 驗證同一物件也不能重綁；這驗證 API 契約，不代表底層 dictionary 不可修改。`test_unresolved_device_metadata_is_rejected` 以 parametrize 測空字串與兩種未解析 serial，共三個案例，並未遍歷 product／build 或非字串。

`test_device_metadata_from_env_is_snapshotted` 用 monkeypatch 在 resolver 建立前後改 host 值，斷言解析與綁定後仍是 before。這驗證模板 snapshot，不驗證 subprocess 繼承的 live environment。

`tests/test_integration/test_integration_static_variables.py::test_runtime_context_end_to_end` 用 tmp_path、write_yaml helper、yaml.safe_load/safe_dump 與 shlex.quote 建立真實 subprocess 流程，斷言 resolved serial、command、PASSED、CSV validation 及原始模板保留。它沒有讀回 JSON 或檢查 CSV 儲存格值；這些不能視為該函式的直接斷言。未知 device 欄位案例使用 pytest.raises 並確認沒有 result.json，未使用 Mock 計算 execute 次數。

```bash
poetry run pytest -q tests/test_unit/test_runtime_context.py
poetry run pytest -q tests/test_integration/test_integration_static_variables.py -k runtime_context
poetry run pytest -q
```

這些技巧沿用既有 pytest 與標準函式庫，沒有新增 fixture 或 decorator。原先缺少的裝置 namespace、未綁定／重綁錯誤與快照案例由上述測試補上；尚缺裝置 path 專用案例、product/build 非法型別、同設定多次 run 的裝置 context 與 retry 專用斷言。

<a id="v1-7-3"></a>

## v1.7.3 — Configuration Validation

來源：f56a44b、ed6cf39、66b37ff 與目前工作目錄；覆蓋及修正見 [矩陣](test_matrix/test_matrix_v1.7.3.md)。

`valid_raw()` 與 `config_with_rules()` 是一般 helper，不是 pytest fixture。每次建立新的設定，避免 mutation 汙染下一個案例。`test_invalid_schema` 用 parametrize 傳入 lambda mutation 和錯誤片段，`pytest.raises(ConfigurationValidationError, match=fragment)` 檢查診斷；match 是 regex，這些片段沒有全面 escape，不能當作完整精確字串比較。

`test_non_mapping_values_report_validation_errors` 疊加兩個 parametrize，產生 11 個位置與四種值的 Cartesian product，共 44 例；空 tuple 表示直接替換 root。scope timeout 同樣以兩個欄位與五個值產生十例。`test_schema_aggregates_multiple_errors` 用 raises 的 ExceptionInfo.value.errors 檢查至少兩個錯誤，不依賴 set 迭代產生的訊息順序。

跨欄位案例使用真實 dataclasses；`dataclasses.replace()` 建立 cleanup lifecycle 變體。Loader 案例用 tmp_path、safe_dump 寫入真實 YAML，先確認模板保留，再用 assignment 改成不存在的 after_step，重新載入並斷言例外；沒有 mock subprocess，也沒有執行 runner。

```bash
poetry run pytest -q tests/test_unit/test_configuration_validation.py tests/test_unit/test_config_loader.py
poetry run pytest -q
```

本次文件工作只補測試描述，不改斷言。既有工作目錄已修正 fixture 拼字、helper 名稱與預期錯誤訊息；這些是測試設定修正，不能擴大解讀為新增產品能力或 Android demo 已通過。


<a id="v1-7-4"></a>

## v1.7.4 — Execution Manifest

來源：0b72805、f6b05dd、4b7fea4 與目前工作目錄；需求與限制見 [矩陣](test_matrix/test_matrix_v1.7.4.md)。

- `tmp_path` 隔離 YAML、run directory 與 manifest；`write_yaml` 是此測試模組的 helper，不是 pytest fixture。
- `shlex.quote(sys.executable)` 與 `-c` 腳本啟動目前 Python，透過 RUN_ARTIFACT_DIR 寫 CSV；這是實際 subprocess，並非 executor mock。
- `monkeypatch.setenv` 設定單一 serial，並以 `dataclasses.replace` 把 env 模板放入 config。只設定環境卻沒有引用，無法驗證 referenced-value masking。
- 同設定兩次建構與修改 repeat 後比較雜湊，分別驗證穩定性與變更敏感性；timestamps 不納入設定雜湊。
- `test_manifest_hashes_canonical_utf8_config` 用區域 dataclass、Unicode 與 Path，再以明確預期 JSON bytes 獨立計算 SHA-256。此 oracle 驗證 canonical 表示，而非只檢查長度。
- 連續呼叫 `save_manifest`、`json.loads` 讀回及 `glob` 檢查暫存檔，只驗證成功覆寫；不表示已測試崩潰或磁碟失敗。
- `pytest.raises(TypeError)` 驗證非 dataclass 輸入。七個測試使用具體 Given／When／Then 描述；本次文件更新不改變測試行為。

```bash
poetry run pytest -q tests/test_unit/test_execution_manifest.py
poetry run pytest -q
```

以上是操作命令；本次實際結果記於 [完成條件](definition_of_done/definition_of_done_v1.7.4.md)。目前沒有 tests/test_unit/test_manifest_hashing.py；canonical hashing 案例位於 test_execution_manifest.py。

<a id="v1-7-5"></a>

## v1.7.5 — Execution Reliability and Safe Finalization

`tests/test_unit/test_safe_finalization.py` 的 `case` fixture 在 `tmp_path` 建立可由 ConfigLoader 載入的設定，再組裝實際 Runner 元件。遮罩與取消原因用 `pytest.mark.parametrize` 覆蓋多組輸入。

- 用 `monkeypatch.setattr` 取代 reporter 或 manifest writer，注入 `OSError`。若要檢查順序，保留原函式並在委派前讀取磁碟上的 JSON。
- 用 `pytest.raises(ExceptionGroup) as error` 取得例外群組，再檢查 `error.value.exceptions`。執行與 teardown 同時失敗的案例比對原始例外物件。
- 以 `dataclasses.replace` 調整巢狀設定，用 `sys.executable` 啟動等待中的子程序。watchdog 觸發後，以報告 metadata 與 cleanup marker 驗證行為；這個案例使用真實 subprocess。
- 測試原子替換失敗時，只替換 `os.replace`。先建立舊檔，再檢查錯誤發生後的原始內容與暫存檔清理。

```bash
poetry run pytest -q tests/test_unit/test_safe_finalization.py tests/test_unit/test_execution_manifest.py
```

這些案例需要 Python 3.11 以上的例外群組 API。[CI 單元測試矩陣](ci/ci_matrix_testing.md) 會安排 Python 3.11 至 3.14 各自執行整個單元 suite。覆蓋範圍見 [測試矩陣](test_matrix/test_matrix_v1.7.5.md)，實際執行紀錄見 [完成條件](definition_of_done/definition_of_done_v1.7.5.md)。

<a id="v1-7-6"></a>

## v1.7.6 — Semantic Fingerprint

在 v1.7.6 tag 的 `test_semantic_fingerprint.py` 中，`test_two_real_runs` 從兩次執行讀回 manifest，確認 run directory 與解析快照雜湊不同、語意指紋相同。`test_effective_inputs_change` 用 `pytest.mark.parametrize` 分別變更命令、逾時與路徑。模組的 `fingerprint` helper 使用 resolver 比較設定，不啟動命令。

<a id="v1-7-7"></a>

## v1.7.7 — Execution Provenance

- `test_basic_sample_loads_with_provenance_tools` 用 `Path(__file__).resolve().parents[2]` 找到專案根目錄，直接載入範例，確認合法工具宣告可通過驗證。此測試不執行命令。
- `test_schema_rejects_unsafe_declarations` 用 `pytest.mark.parametrize` 分開測試絕對路徑與合法名稱搭配非法參數，避免名稱錯誤掩蓋參數驗證缺陷。
- `test_script_and_apk_content_changes_but_semantic_fingerprint_stays` 用 `monkeypatch.chdir(tmp_path)` 固定相對路徑，依序改寫腳本和 APK 位元組，比較三份 manifest。
- `create_git_repo` 在暫存目錄執行真實 Git，找不到 Git 時用 `pytest.skip`。`test_tool_version_changes_and_stdout_is_sanitized` 用 `monkeypatch.setenv` 把假工具目錄放到 PATH 最前面，直接測蒐集器，未經 YAML 驗證。
- `test_prepared_is_saved_after_provenance_and_before_scenario` 用 `monkeypatch.setattr` 包裝 `_run_stage`。先讀磁碟確認 PREPARED 和 APK 雜湊，再呼叫原方法，避免只檢查最終狀態。

```bash
poetry run pytest -q tests/test_unit/test_semantic_fingerprint.py tests/test_unit/test_execution_provenance.py
```

`test_worker_failure_preserves_run` 用 `pytest.param(..., id=...)` 區分逾時、非零退出與無效 JSON。測試用 `monkeypatch.chdir(tmp_path)` 讓子程序執行暫存的 `runner.provenance_worker`。父程序仍使用正式的逾時與錯誤處理邏輯。案例讀回 manifest 和 result，分別確認蒐集失敗與 CSV 測試成功。

`test_missing_tool_is_partial` 用 `monkeypatch.setenv` 將 PATH 限定在暫存目錄，確認找不到工具時仍保留成功的檔案觀測。單獨執行這四個案例可用以下命令。

```bash
poetry run pytest -q tests/test_unit/test_execution_provenance.py -k 'worker_failure or missing_tool'
```

詳見[測試矩陣](test_matrix/test_matrix_v1.7.7.md)與[驗證紀錄](definition_of_done/definition_of_done_v1.7.7.md)。

<a id="v1-7-8"></a>

## v1.7.8 — Secret Management

執行 `poetry run pytest -q tests/test_unit/test_secret_management.py`。使用合成值，避免把真實憑證寫入 pytest 的失敗訊息或暫存檔。

- `configured()` 產生暫存 YAML，`script()` 建立真的 Python 子程序腳本。用 `monkeypatch.setenv` 或 `delenv` 控制來源。成功案例用 `capsys.readouterr().out` 檢查主控台，再用 `managed_texts()` 逐一讀取 JSON 與 log。外部文字檔另行斷言。
- `test_cancellation_runs_cleanup_and_redacts` 用標準函式庫 `threading.Timer` 觸發取消，再讀取清理標記。這個案例沒有送出作業系統訊號。
- `monkeypatch.setattr` 分別替換 runner 模組引用的 `save_manifest`、`collect_provenance` 或 executor 的 `execute`，隔離寫入失敗、觀測值洩漏與例外訊息。Fake provider 直接測試 `resolve_secrets`。
- 串流案例將多次 `feed()` 和最後一次 `finish()` 的回傳值串接後比對，涵蓋跨片段重疊與重複值。參數化的無效值有兩筆相同 LF，未直接測到 CR 或 NUL。

詳見[測試矩陣](test_matrix/test_matrix_v1.7.8.md)與[驗證紀錄](definition_of_done/definition_of_done_v1.7.8.md)。
