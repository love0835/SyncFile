# SyncFile

Windows 桌面檔案同步工具，透過 **SFTP / SSH** 把本地資料夾單向鏡像到遠端主機。
以 Python + PyQt6 撰寫，用 PyInstaller 打包成 `.exe` 於 Windows 執行。

## 功能

- **單向鏡像同步**：以本地為來源，不同就覆蓋遠端；可選「在遠端刪除本地不存在的檔案」達成完整鏡像。
- **自動偵測**：`watchdog` 監看本地檔案異動，debounce 後立即推送；另可設定週期性完整掃描。
- **立即完整同步**：一鍵把整個資料夾推送至遠端。
- **黑／白名單**：
  - 可切換 **黑名單**（排除符合規則）或 **白名單**（只同步符合規則）。
  - 規則支援 glob：`*.log`、`.git/`、`temp/*.tmp`、`node_modules`、`build*/` 等。
  - UI 右側顯示檔案樹，**綠色底色 = 會傳輸**、**紅色底色 = 會略過**，一目了然。
- **方案存檔**：連線設定、本地／遠端路徑、規則、自動同步間隔可命名儲存，隨時切換。方案檔為 JSON，存放於 `%USERPROFILE%\.syncfile\profiles\`。
- **傳輸安全**：SSH 密碼或金鑰認證（金鑰檔路徑可選）。密碼預設不寫入方案檔，需勾選才會明文存檔。

## 安裝與執行（開發模式）

需要 Python 3.10+ 與 Windows。

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

## 打包成 exe

### 方式 A：自己在 Windows 本機打包

雙擊或於 `cmd` 中執行：

```bat
build.bat
```

完成後會在 `dist\SyncFile.exe` 產出單檔可執行檔，直接雙擊即可使用，不需再裝 Python。

### 方式 B：用 GitHub Actions 雲端打包（不用本機裝 Python）

已內建 `.github/workflows/build-windows.yml`：每次 push 到任何分支都會在
`windows-latest` runner 上自動執行 PyInstaller，打包完的 `SyncFile.exe` 會以
**Artifact** 形式上傳。步驟：

1. 將此 repo 推送到 GitHub。
2. 開啟 repo → **Actions** 分頁 → 點最新一次 **Build Windows exe** 執行紀錄。
3. 頁面最下方 **Artifacts** 區塊，下載 `SyncFile-windows.zip`，解壓縮即得 `SyncFile.exe`。
4. 若要手動觸發一次新建置：Actions → Build Windows exe → **Run workflow**。
5. 建立 git tag（例如 `v1.0.0`）再 push，同一份 exe 會自動附加到對應的 GitHub Release。

## 使用流程

1. 開啟 `SyncFile.exe`。
2. 在 **「連線與路徑」** 分頁填入：
   - 本地資料夾（要同步的來源）
   - 遠端主機 / 連接埠 / 使用者 / 密碼或金鑰
   - 遠端目錄（目標路徑，不存在會自動建立）
3. 點 **「連線測試」**，日誌顯示「連線 成功」即可。
4. 切到 **「黑／白名單規則」** 分頁：
   - 選模式（黑名單 / 白名單）
   - 新增規則（每行一條 glob）
   - 右側檔案樹即時顯示綠 / 紅色標示，確認過濾結果正確
5. 切到 **「同步控制」** 分頁：
   - 需要整個打包上傳 → 按 **「立即完整同步」**
   - 長時間背景自動同步 → 按 **「啟動自動同步」**；`watchdog` 會監看本地每次存檔並推送
   - 如需終止 → **「停止自動同步」** 或 **「取消目前同步」**
6. 滿意的組合可按頂端工具列 **「儲存」** 或 **「另存為…」** 命名方案，下次從下拉選單載入。

## 黑 / 白名單規則語法

| 規則          | 意義                                     |
| ------------- | ---------------------------------------- |
| `*.log`       | 任一層的 `.log` 檔                       |
| `.git/`       | 整個 `.git` 目錄（含其內容）             |
| `node_modules` | 任何路徑段等於 `node_modules` 的目錄／檔 |
| `build*/`     | 以 `build` 開頭的目錄                    |
| `temp/*.tmp`  | `temp` 目錄下的 `.tmp` 檔                |
| `docs/**/*.md` | `docs` 底下所有 `.md`（支援 fnmatch）   |

## 安全說明

- 本工具以 `paramiko` 建立 SSH / SFTP 連線，未驗證主機金鑰（`AutoAddPolicy`），僅適用於你信任的內網 / 個人伺服器。請勿對未知伺服器使用。
- 啟用「在遠端刪除本地已不存在的檔案」時，會在**符合當前過濾規則**的範圍內刪除；不在規則內的檔案不會被動到。請在第一次使用前先以小資料夾試跑。
- 若勾選「連同密碼存入方案檔」，密碼會以**明文**存於使用者目錄下，請自行評估風險。

## 專案結構

```
SyncFile/
├─ syncfile/
│  ├─ __init__.py
│  ├─ __main__.py         # python -m syncfile 入口
│  ├─ main.py             # QApplication 啟動
│  ├─ config.py           # 方案 JSON 讀寫
│  ├─ filter.py           # 黑／白名單規則引擎
│  ├─ sync.py             # SFTP 同步核心
│  ├─ watcher.py          # watchdog 自動偵測
│  └─ ui/
│     ├─ main_window.py   # 主視窗
│     ├─ filter_tree.py   # 檔案樹 (綠／紅預覽)
│     └─ workers.py       # QThread workers
├─ run.py                 # 入口（PyInstaller 指向這裡）
├─ build.bat              # Windows 打包腳本
├─ build.sh               # 其他平台用
├─ requirements.txt
└─ README.md
```
