# 璺ㄥ鐢靛晢璐㈠姟绯荤粺 - Web搴旂敤

鍩轰簬Flask鐨勮法澧冪數鍟嗚储鍔＄鐞哤eb搴旂敤锛屾敮鎸佸骞冲彴鏀跺叆鏍哥畻銆佷粨搴撴垚鏈鐞嗗拰鏅鸿兘鍒嗘瀽銆?
## 鍔熻兘鐗规€?
### 鉁?宸插疄鐜板姛鑳?- **澶氬钩鍙版敹鍏ユ牳绠?*锛氭敮鎸丄mazon銆乀emu銆丼HEIN銆侀€熷崠閫氱瓑骞冲彴
- **浠撳簱鎴愭湰绠＄悊**锛氭敮鎸佸涓捣澶栦粨搴撴垚鏈眹鎬?- **鍒╂鼎璁＄畻**锛氭敹鍏?鎴愭湰=鍒╂鼎锛屾寜甯佺鑷姩璁＄畻
- **Web鐣岄潰**锛氱幇浠ｅ寲鐨勫搷搴斿紡Web鐣岄潰
- **鏅鸿兘鍒嗘瀽**锛氶泦鎴愭櫤璋盇I锛屾彁渚涜秼鍔垮垎鏋愩€佸紓甯告娴嬨€佹櫤鑳介棶绛?- **鏉冮檺绠＄悊**锛氱敤鎴疯璇佸拰鏉冮檺鎺у埗

### 馃毀 寰呭畬鍠勫姛鑳?- 鏇村骞冲彴鐨勬枃浠惰В鏋愬櫒
- 楂樼骇鎶ヨ〃鍔熻兘
- 鏁版嵁瀵煎嚭浼樺寲
- 鎬ц兘浼樺寲

## 鎶€鏈爤

- **鍚庣**: Flask 3.0
- **鏁版嵁搴?*: SQLite + SQLAlchemy
- **鍓嶇**: Bootstrap 5 + Chart.js
- **LLM**: 鏅鸿氨AI GLM-4
- **璁よ瘉**: Flask-Login

## 蹇€熷紑濮?
### 1. 瀹夎渚濊禆

```bash
cd web_app
pip install -r ../requirements.txt
```

### 2. 閰嶇疆鐜鍙橀噺

澶嶅埗`.env.example`涓篳.env`骞跺～鍐欓厤缃細

```bash
cp .env.example .env
```

缂栬緫`.env`鏂囦欢锛?```env
FLASK_ENV=development
SECRET_KEY=your-secret-key-here
ZHIPU_API_KEY=your-zhipu-api-key-here
```

### 3. 鍚姩搴旂敤

**Windows:**
```bash
start.bat
```

**Linux/Mac:**
```bash
python app.py
```

### 4. 璁块棶搴旂敤

鎵撳紑娴忚鍣ㄨ闂細http://localhost:5000

**榛樿璐﹀彿:**
- 鐢ㄦ埛鍚? `admin`
- 瀵嗙爜: `admin123`

## 椤圭洰缁撴瀯

```
web_app/
鈹溾攢鈹€ app.py                    # Flask涓诲簲鐢?鈹溾攢鈹€ config.py                 # 閰嶇疆鏂囦欢
鈹溾攢鈹€ extensions.py             # Flask鎵╁睍
鈹溾攢鈹€ ../requirements.txt      # 渚濊禆鍒楄〃
鈹溾攢鈹€ .env.example              # 鐜鍙橀噺绀轰緥
鈹溾攢鈹€ start.bat                 # Windows鍚姩鑴氭湰
鈹?鈹溾攢鈹€ models/                   # 鏁版嵁妯″瀷
鈹?  鈹溾攢鈹€ user.py              # 鐢ㄦ埛妯″瀷
鈹?  鈹溾攢鈹€ platform_revenue.py  # 骞冲彴鏀跺叆妯″瀷
鈹?  鈹溾攢鈹€ warehouse_cost.py    # 浠撳簱鎴愭湰妯″瀷
鈹?  鈹斺攢鈹€ profit_summary.py    # 鍒╂鼎姹囨€绘ā鍨?鈹?鈹溾攢鈹€ routes/                   # 璺敱钃濆浘
鈹?  鈹溾攢鈹€ main.py              # 涓昏矾鐢?鈹?  鈹溾攢鈹€ upload.py            # 鏂囦欢涓婁紶API
鈹?  鈹溾攢鈹€ report.py            # 鎶ヨ〃API
鈹?  鈹溾攢鈹€ analysis.py          # 鍒嗘瀽API
鈹?  鈹斺攢鈹€ auth.py              # 璁よ瘉璺敱
鈹?鈹溾攢鈹€ services/                 # 鏈嶅姟灞?鈹?  鈹溾攢鈹€ file_service.py      # 鏂囦欢澶勭悊鏈嶅姟
鈹?  鈹溾攢鈹€ profit_service.py    # 鍒╂鼎璁＄畻鏈嶅姟
鈹?  鈹斺攢鈹€ llm_service.py       # LLM鍒嗘瀽鏈嶅姟
鈹?鈹溾攢鈹€ templates/                # 妯℃澘鏂囦欢
鈹?  鈹溾攢鈹€ base.html            # 鍩虹妯℃澘
鈹?  鈹溾攢鈹€ index.html           # 棣栭〉
鈹?  鈹溾攢鈹€ upload.html          # 涓婁紶椤?鈹?  鈹溾攢鈹€ report.html          # 鎶ヨ〃椤?鈹?  鈹斺攢鈹€ analysis.html        # 鍒嗘瀽椤?鈹?鈹斺攢鈹€ static/                   # 闈欐€佹枃浠?    鈹溾攢鈹€ css/                 # 鏍峰紡鏂囦欢
    鈹溾攢鈹€ js/                  # JavaScript鏂囦欢
    鈹斺攢鈹€ img/                 # 鍥剧墖鏂囦欢
```

## API鏂囨。

### 璁よ瘉API

- `POST /auth/login` - 鐧诲綍
- `GET /auth/logout` - 鐧诲嚭
- `POST /auth/register` - 娉ㄥ唽锛堢鐞嗗憳锛?
### 涓婁紶API

- `POST /api/upload/platform` - 涓婁紶骞冲彴璐﹀崟
- `POST /api/upload/warehouse` - 涓婁紶浠撳簱璐﹀崟
- `POST /api/upload/batch` - 鎵归噺涓婁紶

### 鎶ヨ〃API

- `GET /api/report/monthly` - 鑾峰彇鏈堝害鎶ヨ〃
- `GET /api/report/revenue` - 鑾峰彇鏀跺叆鎶ヨ〃
- `GET /api/report/cost` - 鑾峰彇鎴愭湰鎶ヨ〃
- `POST /api/report/export/excel` - 瀵煎嚭Excel
- `GET /api/report/statistics` - 鑾峰彇缁熻鏁版嵁

### 鍒嗘瀽API

- `POST /api/analysis/trend` - 瓒嬪娍鍒嗘瀽
- `POST /api/analysis/anomaly` - 寮傚父妫€娴?- `POST /api/analysis/report` - 鐢熸垚鎶ュ憡
- `POST /api/analysis/qa` - 鏅鸿兘闂瓟

## 浣跨敤鎸囧崡

### 1. 涓婁紶骞冲彴璐﹀崟

1. 鐐瑰嚮"鏂囦欢涓婁紶"鑿滃崟
2. 閫夋嫨骞冲彴绫诲瀷锛圓mazon/Temu/SHEIN/閫熷崠閫氾級
3. 閫夋嫨鏂囦欢骞朵笂浼?4. 绯荤粺鑷姩瑙ｆ瀽骞朵繚瀛樻暟鎹?
### 2. 涓婁紶浠撳簱璐﹀崟

1. 鐐瑰嚮"鏂囦欢涓婁紶"鑿滃崟
2. 閫夋嫨浠撳簱绫诲瀷
3. 涓婁紶浠撳簱璐﹀崟鏂囦欢
4. 绯荤粺鑷姩瑙ｆ瀽鎴愭湰鏁版嵁

### 3. 鏌ョ湅鎶ヨ〃

1. 鐐瑰嚮"鎶ヨ〃鏌ョ湅"鑿滃崟
2. 閫夋嫨鏈堜唤绛涢€?3. 鏌ョ湅鏀跺叆銆佹垚鏈€佸埄娑︽暟鎹?4. 鍙鍑篍xcel鎶ヨ〃

### 4. 鏅鸿兘鍒嗘瀽

1. 鐐瑰嚮"鏅鸿兘鍒嗘瀽"鑿滃崟
2. 閫夋嫨鍒嗘瀽绫诲瀷锛?   - **瓒嬪娍鍒嗘瀽**锛氬垎鏋愬埄娑﹁秼鍔垮拰鍙樺寲
   - **寮傚父妫€娴?*锛氭娴嬪紓甯镐氦鏄?   - **鐢熸垚鎶ュ憡**锛氳嚜鍔ㄧ敓鎴愭湀搴︽姤鍛?   - **鏅鸿兘闂瓟**锛氳嚜鐒惰瑷€鎻愰棶

## 閰嶇疆璇存槑

### 鏁版嵁搴撻厤缃?
榛樿浣跨敤SQLite锛屾暟鎹瓨鍌ㄥ湪`finance.db`鏂囦欢涓€?
### LLM閰嶇疆

闇€瑕佺敵璇锋櫤璋盇I鐨凙PI瀵嗛挜锛?1. 璁块棶 https://open.bigmodel.cn/
2. 娉ㄥ唽璐﹀彿骞剁敵璇稟PI瀵嗛挜
3. 灏嗗瘑閽ュ～鍏.env`鏂囦欢

### 鏂囦欢涓婁紶閰嶇疆

- 鏈€澶ф枃浠跺ぇ灏忥細16MB
- 鏀寔鏍煎紡锛?csv, .xlsx, .xls
- 涓婁紶鐩綍锛歚uploads/`

## 寮€鍙戞寚鍗?
### 娣诲姞鏂板钩鍙拌В鏋愬櫒

1. 鍦╜services/file_service.py`涓坊鍔犺В鏋愭柟娉?2. 鍦╜parsers`瀛楀吀涓敞鍐?3. 娴嬭瘯瑙ｆ瀽閫昏緫

### 娣诲姞鏂扮殑鍒嗘瀽鍔熻兘

1. 鍦╜services/llm_service.py`涓坊鍔犲垎鏋愭柟娉?2. 鍦╜routes/analysis.py`涓坊鍔燗PI绔偣
3. 鍦ㄥ墠绔坊鍔犲搴旂晫闈?
## 鏁呴殰鎺掓煡

### 甯歌闂

**Q: 鍚姩鏃舵姤閿?鎵句笉鍒版ā鍧?**
A: 纭繚宸插畨瑁呮墍鏈変緷璧栵細`pip install -r ../requirements.txt`

**Q: 鐧诲綍澶辫触**
A: 妫€鏌ユ暟鎹簱鏄惁姝ｇ‘鍒濆鍖栵紝榛樿璐﹀彿锛歛dmin/admin123

**Q: LLM鍒嗘瀽澶辫触**
A: 妫€鏌.env`鏂囦欢涓殑`ZHIPU_API_KEY`鏄惁姝ｇ‘

**Q: 鏂囦欢涓婁紶澶辫触**
A: 妫€鏌ユ枃浠舵牸寮忔槸鍚︽敮鎸侊紝鏂囦欢澶у皬鏄惁瓒呰繃16MB

## 瀹夊叏寤鸿

1. **淇敼榛樿瀵嗙爜**锛氶娆＄櫥褰曞悗绔嬪嵆淇敼admin瀵嗙爜
2. **璁剧疆寮哄瘑閽?*锛氬湪`.env`涓缃鏉傜殑`SECRET_KEY`
3. **闄愬埗璁块棶**锛氱敓浜х幆澧冧腑璁剧疆闃茬伀澧欒鍒?4. **瀹氭湡澶囦唤**锛氬畾鏈熷浠絗finance.db`鏁版嵁搴撴枃浠?
## 鏇存柊鏃ュ織

### v1.0.0 (2026-03-03)
- 鉁?鍒濆鐗堟湰鍙戝竷
- 鉁?瀹炵幇鏍稿績鍔熻兘锛氭敹鍏ユ牳绠椼€佹垚鏈鐞嗐€佸埄娑﹁绠?- 鉁?Web鐣岄潰鍜孉PI鎺ュ彛
- 鉁?LLM鏅鸿兘鍒嗘瀽闆嗘垚
- 鉁?鐢ㄦ埛璁よ瘉鍜屾潈闄愮鐞?
## 璁稿彲璇?
鏈」鐩粎渚涘唴閮ㄤ娇鐢ㄣ€?
## 鑱旂郴鏂瑰紡

濡傛湁闂锛岃鑱旂郴寮€鍙戝洟闃熴€?
