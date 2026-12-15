# Scopes Tool WebUI 與 Desktop 使用指南

瀏覽器 WebUI 與 Electron Desktop 共用相同控制介面及本指南，使用 Core 的型號、
能力與安全規則。確切支援的型號／Backend／Transport 組合及選配功能限制，
請查閱[支援型號](../core/supported-models.zh-TW.md)。

## WebUI／Desktop 介面的功能

使用 WebUI 或 Desktop 可檢視示波器設定、控制擷取與觸發、設定通道與量測、
將截圖與波形取回電腦、儲存至儀器，以及執行支援的記錄、擷取或序列工作流程。
串列解碼、分段記憶體、波形產生等選用功能取決於連線型號及已安裝的選配。
兩種介面均在連接儀器的電腦本機執行，不是雲端或遠端控制服務。

## 選擇操作介面

Windows 發行包提供三種一般使用者可啟動的執行檔，皆共用相同的 Core；
瀏覽器 WebUI 與 Desktop 也共用圖形操作介面。

| 執行檔 | 操作介面 | 適合用途 |
| --- | --- | --- |
| `scopes-tool.exe` | CLI 命令列 | 命令操作、腳本與自動化 |
| `scopes-tool-webui-launcher.exe` | 瀏覽器 WebUI | 在本機瀏覽器中使用圖形介面 |
| `Scopes Tool.exe` | Desktop | 在獨立應用程式視窗中使用圖形介面 |

本指南說明瀏覽器 WebUI 與 Desktop。若要開啟隨附的 CLI 指南，
請在解壓後的發行包資料夾中開啟 PowerShell 並執行
`.\scopes-tool.exe user-guide --lang zh-TW`。若是 Python 安裝，請使用
`scopes-tool user-guide --lang zh-TW`。

## 啟動與關閉應用程式

Windows 目錄封裝請保留所有解壓縮檔案，包括唯一共用的 `_internal` 目錄。
Desktop 啟動 `Scopes Tool.exe`；瀏覽器 Launcher 啟動
`scopes-tool-webui-launcher.exe`。已安裝的 Python 應用程式提供
`scopes-tool-webui-launcher` 命令。

瀏覽器 Launcher 啟動 Localhost Server，確認服務身分與就緒後開啟瀏覽器。

- 未明確指定連接埠時，從 8025 開始最多嘗試 100 個連接埠；必要時可在 Launcher 手動輸入。 明確指定且已占用的連接埠會直接失敗，不自動改用其他連接埠。
- 直接執行 `scopes-tool-webui` 的 Server 預設為 `127.0.0.1:8025`，不提供 Launcher 視窗。

- 關閉 Launcher 才會停止其 Server；只關閉瀏覽器分頁不會停止服務。
- 關閉 Desktop 視窗會要求 Host 關閉；兩者都會等待工作與 Session 清理。
- 若顯示 **Shutdown incomplete** 或清理警告，請保留應用程式，待操作完成後重試關閉。
- 阻塞中的 VISA I/O 不會被強制中斷，關閉時也不會隱含執行 Safe Cleanup。

## 畫面總覽

| 區域 | 用途 |
| --- | --- |
| 頁首 | 切換語言、主題及開啟說明。 |
| 裝置 / 資源（Device / Resource） | 選擇 VISA 資源、掃描裝置及查看偵測型號；在設定齒輪選擇執行模式、VISA 後端或規劃型號。 |
| 支援裝置（Supported devices） | 查看目前支援的連線；後端分頁只篩選清單，不會切換實際使用的 VISA 後端。 |
| 即時資料（Live Data）／模擬資料（Simulation Data） | 讀取通道、水平設定、觸發及擷取狀態快照。 |
| 基本控制（Basic Controls） | 執行、停止、單次擷取、強制觸發、截圖捷徑及共用電腦端輸出資料夾。 |
| 指令（Commands） | 點擊「顯示更多指令」（Show more commands），開啟指令瀏覽器及工作區；選擇分類、群組（若有）與指令，再編輯該工作區的參數。 |
| 工作區結果（Workspace Result） | 查看所選指令及目前執行情境最近一次成功的結果。 |
| 結果／工作歷史（Result / Result History） | 查看已提交工作、進度、完成或失敗狀態。 |
| 結果詳細資料（Result Detail） | 查看所選工作的完整結果及原始診斷資訊。 |

## 語言、主題與離線 Help

使用頁首切換 English／繁體中文，以及 System／Light／Dark 主題。

- 語言偏好儲存在瀏覽器 Local Storage，主題使用既有本地 Cookie。
- Launcher 本身僅提供英文。
- Command ID、Model ID、SCPI、VISA Resource、JSON Key
  與原始診斷保持原文。

**Help** 依目前介面語言開啟已封裝的指南，並傳遞目前主題偏好。

- 瀏覽器 WebUI 開啟新分頁；Desktop 使用系統預設瀏覽器開啟相同的本地 WebUI Help，
  閱讀時請保持 Desktop 執行。
- 沒有獨立的 Desktop Help Bundle。
- Help 不需要網際網路，但由 WebUI 提供的頁面需要本地 Server 持續執行。

## 選擇模式與裝置

- 先使用 **Simulate** 在無硬體環境練習。選擇已註冊的規劃型號，Core 模擬器會提供
  其身分及能力；啟用儲存時，模擬輸出仍會寫入檔案。
- **Dry-run** 只規劃已有 Core Planner 的命令，許多設定及流程在此模式不可用，
  也不會開啟儀器 Session。

使用 **Live** 時：

1. 確認探棒、輸入額定值、DUT、擷取及觸發條件。
2. 在 Device / Resource 設定選擇 System VISA 或 PyVISA-py。
   System VISA 需要另外安裝 Keysight IO Libraries 或 NI-VISA，絕不自動改用 `@py`。
3. 輸入確切 VISA Resource，或明確執行搜尋。搜尋使用 Live-only Discovery，
   可能開啟列出的 Resource 並查詢 `*IDN?`。不要猜測儀器位址或將範例佔位符當成裝置。
4. 選擇目標 Resource 並等待識別。偵測到的 `*IDN?` 型號具權威性，規劃型號不可覆蓋。
5. 使用 Supported Devices 與命令可用性說明，確認連線已開放 Product Live 後再操作。

- 七個註冊型號皆開放 System VISA USB。
- System VISA TCPIP 與 `@py` TCPIP
  只開放 DSOX4024A、DSOX4034A、TBS2074。
- `@py` USB 未開放 Product Live。
- Bluetooth、GPIB、ASRL、自訂 Backend 不會因此取得支援。
- 識別與搜尋是診斷，不代表授權其他操作。

- 變更模式、Resource 或規劃型號會改變結果情境，不可將前一情境的數值當成目前儀器狀態。
- 選擇支援的裝置後可能自動讀取一次 Live Data Snapshot；Live Data 不會持續輪詢或串流波形。

初始模式為 Live。Simulate 與 Dry-run 不提供 Scan Device，請改在設定中選擇規劃型號。
切換 VISA 後端會清除畫面上的掃描結果及識別資訊；執行 Live 指令前請重新確認資源及
其身分。支援裝置清單僅供查閱，不代表該儀器的所有指令均已開放。

## 第一次模擬操作

1. 啟動 Desktop 或瀏覽器 Launcher，並在 Device / Resource 選擇 **Simulate**。
2. 選擇已註冊的規劃型號。這項無硬體練習不需要使用 Scan Device。
3. 在 Command Browser 選擇可用的唯讀量測，依畫面提供的 **Read** 或 **Run** 動作執行。
4. 到 **Workspace Result** 查看結果，並在 **Result History** 確認工作已完成。日後若要儲存擷取，先設定 **PC output folder**，再用 **Open Folder** 查看。

## 第一次實機操作

依照上述 Live 連線步驟操作。先確認沒有其他 CLI、WebUI、Desktop 或外部程式同時控制
同一台實體示波器。確認偵測型號及連線後，使用「讀取即時資料」（Read live data）檢視
目前設定。點擊「顯示更多指令」，選擇支援的唯讀量測，選擇已顯示且有有效擷取訊號的
通道，再讀取結果。到工作歷史確認執行成功。只有在探棒、DUT 與觸發條件安全時才
變更設定或啟動擷取；建立通訊不需要先執行 Autoscale。

## 即時資料（Live Data）

Live 模式的即時資料與 Simulate 模式的模擬資料提供唯讀狀態快照，不是持續更新的波形。
通道卡片摘要顯示可取得的通道狀態；
Horizontal 顯示水平刻度與位置；Trigger 顯示可取得的類型、來源、準位、斜率及 Sweep；
Acquisition 分別顯示記憶體模式及處理類型（例如一般、平均或峰值）。

Live 模式變更設定後或需要最新狀態時，請點擊 **讀取即時資料**。選擇支援的實機資源時
可能自動讀取一次；Live 需要已確認身分。

進入 Simulate 或選擇支援的模擬型號時，會讀取一次快照。模擬儀器操作成功後會更新模擬資料，
包含模擬器目前的連續擷取、停止擷取或單次擷取狀態。可使用 **讀取模擬資料** 手動更新。
模擬資料不是實機回讀。Dry-run 不提供快照，也不變更儀器狀態。

實機狀態或模擬狀態顯示最近一次成功快照的本地時間。更新失敗或模擬操作失敗／取消時，
可能仍顯示前次數值與時間並附警告，使用前請檢查狀態。變更裝置或模式會清除快照。
不再需要分段記憶體時，請明確切回 realtime 模式。

## 指令與設定

點擊 **顯示更多指令**（Show more commands）。選擇分類、群組（若有）及指令。
篩選只搜尋目前分類。選擇指令或變更僅供顯示的選項不會執行儀器 I/O。
目前模式未提供的指令可能不顯示；不支援的指令或控制項可能停用並顯示原因。
支援連線或可讀取某設定，不代表所有寫入設定或選用功能均可用。

設定操作請先 **讀取目前設定**（Read current settings，或工作區的 Read 動作），
修改所需欄位後 **Apply**，並檢查回讀。重讀相同設定不會覆蓋未套用的編輯；
部分工作區切換指令或選項時會捨棄編輯。資訊使用 Read，動作及工作流程使用 Run
或專用動作按鈕。同一時間只能執行一個前景操作，裝置管理也受此限制。

### 基本控制與擷取（Acquisition）

| 控制項 | 用途 |
| --- | --- |
| Run | 啟動儀器連續擷取。 |
| Stop | 停止儀器擷取；不同於取消 WebUI 工作。 |
| Single | 啟動單次擷取並等待觸發，但不保證已觸發。 |
| Force Trigger | 強制已準備擷取的儀器觸發；不等待擷取完成。 |
| Screenshot（黑底／白底） | 在支援所選背景時將截圖取回電腦。 |
| Single + Wait（擷取控制） | 啟動單次擷取並在有限逾時內等待完成（預設 5 秒）。逾時強制觸發為選用項目且預設關閉；Advanced 包含輪詢間隔。 |

擷取設定可讀取及套用支援的擷取處理類型與平均次數，選項依型號而異。
自動調整（Autoscale）依訊號調整儀器；Keysight 型號可能提供來源／通道及擷取選項，
目前註冊的 Tektronix 型號只提供基本動作。Autoscale 可能改變通道、時基、觸發、游標、
Math、量測及參考波形顯示，且不會自動還原；使用前請確認影響。

### 系統資訊與診斷

在「系統」（System）選擇「系統資訊」（System Information）並讀取，以查看儀器身分及
可取得的擷取資訊，例如取樣率、擷取點數或記錄長度。這些數值為唯讀，
不是變更擷取記憶體或取樣率的控制項。診斷動作請見下方「工作、結果與停止」。

### 通道與時間軸（Channel／Timebase）

| 設定 | 用途 |
| --- | --- |
| 通道顯示（Channel display） | 開啟或隱藏所選類比通道；擷取前請開啟所需通道。 |
| 垂直刻度 / 範圍（Vertical Scale / Range） | 設定每格電壓或支援的全幅擷取範圍。 |
| 垂直偏移（Vertical Offset） | 調整通道電壓偏移；先讀取可使用依目前刻度計算的格數快填。 |
| Coupling、Probe、Bandwidth limit | 選擇支援的 AC/DC 耦合、探棒衰減及頻寬限制；請與實際探棒及訊號相符。 |
| Impedance、Invert、Units、Vernier、Probe skew、Label | 調整支援的其他通道設定；套用阻抗前請確認輸入安全。 |
| 通道摘要（Channel summary） | 讀取所選通道的可用設定。 |
| 時基刻度（Timebase scale） | 調整每格秒數。 |
| 時間偏移（Time Offset） | 移動水平位置；先讀取可使用依目前 time/div 計算的格數快填。 |
| 時基參考（Timebase reference） | 在支援時選擇 Left、Center 或 Right。 |

選擇通道或時間軸指令，讀取現值，只修改所需欄位，Apply 後確認回讀。
TBS2074 的時間偏移要求 Horizontal Delay Mode 已為 ON，工具不會自動切換。
Tektronix 不提供正規化的全幅範圍或時基參考設定；精確限制請參閱支援型號。

### 觸發與顯示（Trigger／Display）

觸發指令依用途分組，包括支援的邊緣、脈衝寬度／Glitch、Runt、Transition、Delay、
Setup/Hold、Edge burst、TV、Pattern/OR 與外部觸發。實際觸發類型需另行選擇；
選擇指令不會改變目前觸發類型。讀取觸發設定，編輯相關來源、準位、斜率、時序或
條件欄位，再 Apply 該指令。Sweep、Coupling、Reject、Holdoff 為各自的設定。
沒有 Apply All；切換 Trigger 指令或群組會直接捨棄未套用的編輯，不另行確認。

顯示控制可調整支援的標籤顯示、波形持續顯示（適用時為 Minimum、Infinite 或 Timed）、
波形亮度，或清除顯示。先讀取設定再 Apply；清除是獨立動作。
並非所有型號都提供相同的顯示設定。

### 量測（Measurement）

| 工作區 | 用途與操作 |
| --- | --- |
| 單項量測（Single Measurement） | 選擇通道及量測項目；支援 Phase 或 Delay 時另需參考通道。有量測視窗選項時可選擇，再讀取量測。 |
| 多項量測（Multiple Measurements） | 選擇通道與量測項目；支援雙來源量測時新增來源／參考通道配對，再 Run 取得整合結果。 |
| 前面板量測（Front Panel Measurements） | 每次在示波器安裝一個量測；依支援範圍讀取結果、管理量測標記或清除已安裝量測。可用時明確開啟儀器量測頁面。 |
| 進階量測統計（Advanced Measurement Statistics） | 支援的 3000X／4000X 可讀取設定、設定統計顯示、Infinite 或最大次數 2–2000、相對標準差等可用選項。Apply 後使用 Read Statistics 讀取儀器累積統計；Reset 清除累積統計。 |

使用目標通道的有效擷取訊號，確認回傳值及單位。統計由儀器計算，不由瀏覽器計算，
也不會自動輪詢。2000X 不提供進階統計。目前註冊的 Tektronix 型號支援各自的
單來源量測子集及前面板量測安裝，不提供與 Keysight 相同的雙來源量測、結果查詢或
進階統計控制。精確項目及限制請參閱支援型號。

### 游標、FFT / MATH 與參考波形

- 游標（Cursor）：讀取游標狀態，選擇支援的來源並依需要輸入 X1/X2 時間或 Y1/Y2
  電壓位置，再套用手動設定。回讀顯示可取得的位置與差值；關閉游標是獨立動作。
  TBS2074 提供功能選擇器，選擇游標來源可能重設擷取。較舊的註冊 Tektronix 型號支援單軸子集。
- FFT / MATH：選擇功能及支援的來源，先讀取現有設定再套用。FFT 依支援範圍提供
  頻率中心／跨度及視窗，4000X 提供更多控制。Math 依型號提供顯示、垂直設定、
  算術運算、轉換、濾波、視覺化或組合來源。讀取不同 Math 類別時，可能回報目前
  啟用的運算，而非所選類別的設定。這些使用一般參數表單，不是獨立的波形分析應用程式。
- 參考波形（Reference waveform）：選擇支援的參考槽位與來源，使用 Save and Display
  儲存、顯示及回讀參考波形。Read Reference State 查看所選槽位，Clear 為獨立動作。
  Reference Waveform Display 在支援時控制槽位 1、2 的顯示。參考標籤（Reference labels）
  編輯所選標籤，其標籤顯示設定是儀器全域設定，而非單一參考波形。
  TDS2024B 與 TBS1052B 不提供參考記憶體。

### 註解、DVM、WGEN 與示範訊號

- 註解（Annotation）：讀取目前註解，編輯文字、顏色、背景及支援的槽位／位置後套用。
  編輯不會開啟註解；請使用明確的開啟／關閉控制。Clear 清除文字。
- DVM：選擇支援的來源及量測模式，依可用功能設定自動量程或啟用，再讀取 DVM 數值。
  此功能可能需要已安裝的選配。
- WGEN：讀取產生器設定，依支援範圍選擇功能、頻率、振幅、偏移或負載並個別 Apply。
  設定數值不會開啟輸出。
- 示範訊號（Demo Signals）：讀取 DEMO 設定，選擇支援的功能或相位後個別套用。
  設定數值不會啟用輸出。

確認 DUT、接線、負載與訊號準位後，才使用 WGEN 或 DEMO 的明確輸出動作。
這些功能不是每個型號均可使用，規劃型號不代表儀器已安裝選配。

### 串列與搜尋（Serial／Search）

在支援串列分析時，於串列解碼設定（Serial Decode）選擇 Bus，讀取目前設定，
選擇目標協定並設定顯示與協定欄位。Apply decode settings 套用已變更設定並回讀。
可設定的協定依型號包括 UART、I2C、SPI、CAN。已辨識但不支援的協定可能只顯示，
不提供可編輯設定。

串列觸發（Serial Trigger）使用 Bus 目前的解碼協定，請設定該協定的觸發條件，
而不是在觸發工作區改選協定。串列資料清單（Serial Lister）可讀取顯示／時間參考狀態
並匯出解碼 CSV；依需要先開啟目標解碼顯示，讀取 Lister 不會自動開啟。
輸入匯出檔名，資料寫入共用電腦端輸出資料夾。切換 Serial Bus 或待套用解碼協定時，
若會捨棄相關未套用編輯，介面會先確認。

搜尋提供狀態、模式、計數、支援的事件導覽及串列搜尋條件。先讀取所選指令再編輯；
計數為唯讀。串列搜尋請選擇協定指令及 Bus，讀取串列設定、編輯條件後 Apply。
此操作不會另行開啟搜尋或改變解碼模式。切換 Search 指令或 Bus 會捨棄未套用編輯，
導覽本身不會查詢儀器。

### 分段記憶體（Segmented Memory）

讀取目前分段記憶體狀態。在支援型號上設定段數，使用 Enter 或 Apply 選擇分段模式。
選擇 Segment 可查看其狀態及可取得的時間標記。分段擷取（Segmented capture）在
Live／Simulate 使用已設定的段數，並自行啟動及等待擷取。選擇通道、點數與格式後啟動擷取。
Dry-run 則使用規劃段數。完成後若不再需要分段記憶體，使用 Exit 離開；
不要假設擷取或取消會自動退出此模式。

指令瀏覽器不提供 Setup Recall 或任意 SCPI。

## 輸出資料夾與儲存資料

在 Basic Controls 設定共用 **PC output folder**；空白代表 `data`。

- **Select Folder** 使用 Windows 資料夾選擇器，取消不改變原值。
- **Open Folder** 必要時建立有效目錄，並透過 Windows Shell 開啟。
- 此設定屬於瀏覽器 Session，提交工作時會保留該次使用值。

截圖與波形擷取將電腦端檔案寫到此根目錄，工作流程使用各自子目錄。

- Serial Lister Export 必須輸入檔名，且不覆寫既有檔案。
- 輸出失敗會回報錯誤，不會默默改用其他資料夾。
- 沒有電腦端產物的工作不建立或驗證資料夾；Dry-run 只規劃路徑。

Save Image、Save Waveform、Save Setup 使用儀器端儲存空間，不產生電腦下載，
也不繼承 PC output folder。

- 圖片及波形儲存必須各自指定檔名；Setup 使用槽位或儀器端檔案。
- TDS2024B 與 TBS1052B 不提供 Setup、Reference Memory 或儀器端儲存。
- TBS2074 支援原生黑底 PNG 截圖；TDS2024B BMP 與 TBS1052B JPEG 各有其限制。
- Tektronix 波形擷取使用已顯示通道、BYTE，最多要求 1000 點，不會自動開啟隱藏通道。

### 取回截圖或波形

在基本控制選擇截圖捷徑，或在擷取資料（Capture）選擇 Screenshot 指令，
使用支援的背景／格式。波形擷取前先開啟所需通道，並在儀器完成有效擷取。
選擇通道、要求點數及支援的傳輸格式後 Run。獨立波形擷取讀取既有擷取資料，
不會啟動新的觸發擷取或開啟隱藏通道。檢查結果中的實際／要求點數及檔案數，
再使用 Open Folder 查看電腦端檔案。

### 儲存至儀器

在儲存 / 匯出（Save / Export）選擇 Save Image、Save Waveform 或 Save Setup。
讀取可用的儲存設定，只套用所需項目，輸入明確目的地並檢查預覽後儲存。
圖片與波形使用儀器端路徑及各自檔名，不會自動加入副檔名。
TBS2074 儲存波形時另需指定來源通道。Setup 使用支援的儀器槽位或檔案，
不繼承圖片／波形路徑；Save Setup 工作區只提供儲存，不提供還原。

## 工作流程與 Generic Sequence

在指令瀏覽器開啟「工作流程」（Workflow）。選擇任務，再依該任務的畫面設定支援的
通道、量測、次數、間隔、條件、觸發逾時及儲存選項。第一次檢查新設定時，
請先採用少量且有上限的次數。

| 工作流程 | 適用情境 |
| --- | --- |
| 量測記錄（Measurement log） | 依設定間隔重複記錄量測；選擇支援的通道與項目或通道配對。 |
| 量測直到條件成立（Measure until） | 依設定門檻、符合條件要求及時間上限監控量測。 |
| 批次擷取（Periodic Capture） | 依設定間隔重複讀取波形資料，執行有限次數。 |
| 擷取直到條件成立（Capture until） | 以運算子與門檻評估所選通道的波形指標。設定擷取通道、條件通道、點數、格式、1–255 次符合、逾時與間隔。啟用儲存時，符合條件會儲存剛評估的同一次多通道擷取，不會重新擷取。 |
| 擷取監看（Capture monitor） | 在有界限的滾動視窗查看重複波形記錄及整個作業統計。 |
| 觸發量測迴圈（Triggered measurement loop） | 依所選量測項目、觸發與執行限制重複等待觸發並量測。 |
| 觸發擷取序列（Triggered capture series） | 啟動並等待多次觸發擷取，再取回波形。 |

批次擷取、擷取直到條件成立、擷取監看均讀取已擷取波形；請先開啟所需通道並完成有效擷取。
觸發擷取序列與分段擷取自行啟動及等待擷取。Dry-run 只提供已有規劃功能的流程，
例如批次擷取與量測記錄僅限 Live／Simulate。在有提供時使用 **Save results to files**
控制是否儲存結果；獨立擷取一定儲存檔案。

### 擷取監看（Capture monitor）

選擇通道、點數、格式、有限擷取次數、相對間隔與保留點數。預設儲存結果；
關閉可執行只在畫面查看、不產生流程檔案的作業。Run 後查看擷取次數、保留摘要、
圖表及通道統計。保留上限以各通道計算，必要時丟棄最舊的完整擷取記錄。
統計涵蓋所有觀察樣本；圖表與儲存 CSV 只涵蓋保留歷史。水平圖軸使用全域樣本索引，
不是單次連續擷取的時間軸，相鄰記錄之間可能有空隙。將游標移至圖表上可查看保留樣本。
這不是連續即時波形串流。

### Generic Sequence

在 Workflow / Automation 選擇「序列」（Sequence）。依順序新增步驟、設定各步驟參數及
迴圈次數。可載入或儲存可重複使用的 .sequence.json／JSON 文件，序列編輯器會在執行前驗證文件。

| 動作 | 用途 |
| --- | --- |
| wait | 等待設定的時間。 |
| single | 啟動單次擷取。 |
| wait-trigger | 在設定限制內等待觸發。 |
| measure | 讀取支援的量測。 |
| capture | 取回既有擷取波形資料。 |
| screenshot | 將儀器畫面儲存至電腦。 |
| cleanup | 明確要求支援的清理動作；使用前請確認影響。 |

序列允許 1–255 個步驟、1–255 次迴圈，最多 65,025 次步驟執行，
每個迴圈最多 10 個 capture/screenshot 步驟合計。可用動作依型號能力限制。
Save results to files 預設開啟；包含 capture 或 screenshot 步驟時不可關閉。
Run 會將整個序列提交為一個工作；請查看步驟進度及 Result Detail。
使用 Dry-run 可在無硬體情況下驗證計畫。序列不接受任意 SCPI，也不會自動還原所有設定。

## 工作、結果與停止

Result History 顯示進度及 `queued`、`running`、`completed`、`failed`、`cancelled`。

- Workspace Result 顯示該命令及執行情境最近的成功結果，後續失敗不會清除它。
- 完整結構化內容與原始診斷請查看 Result Detail，檔案請使用 Open Folder。
- 介面不另外提供產物下載連結。

- Cancel 立即取消尚在佇列的工作；
- 執行中的工作接受合作式停止要求，直到 Core 執行與
  清理完成前仍維持 Running。
- 已完成部分可能保留在產物內；取消不會自動還原所有設定，
  也不執行 Safe Cleanup。
- 不要將停止要求誤認為關閉完成。
- Segmented Capture 保留實際 Core 終態，包括較晚收到取消要求前已完成的結果。

- Doctor 在唯讀 Snapshot 前檢查既有狀態，最後再檢查一次；讀取狀態可能消耗錯誤項目。
- Smoke 會量測、傳輸波形與截圖，並做最後狀態檢查。
- WebUI 的 **Save diagnostic artifacts** 預設關閉；啟用時使用共用 PC 輸出根目錄。
- 請考量影響後明確執行診斷。

## 疑難排解與限制

| 現象 | 處理方式 |
| --- | --- |
| Launcher 無法啟動 | 檢查所選本地連接埠，提供手動備援時可改用手動連接埠。 |
| Resource 出現但命令停用 | 檢查偵測身分、Backend、Transport、執行模式及支援原因。 |
| System VISA 失敗 | 安裝或修復外部 IVI Runtime；`@py` 只適用於其已開放連線。 |
| 設定顯示舊值 | 確認執行情境、明確 Read，Apply 前檢查未套用編輯。 |
| 擷取或截圖失敗 | 檢查已顯示通道、型號格式／點數限制、儀器儲存與電腦權限。 |
| Help 無法載入 | 保持本地 Server／Desktop 執行，並確認解壓縮安裝完整。 |
| 無法完成關閉 | 等待 VISA I/O 與清理完成，閱讀警告後重試關閉。 |

- WebUI 僅限 Localhost，沒有遠端存取、身分驗證、多儀器 Session、WebSockets、
  一般波形串流或自動 Live Data 輪詢。
- FFT 與 Advanced Math 使用 Metadata 驅動表單，
  並非每項 Core 功能都有專用編輯器。
- 介面刻意未提供的操作請使用 CLI 或已記載的整合 API。
- 分享日誌或儲存檔案前，請移除私人 Resource 位址與序號。
