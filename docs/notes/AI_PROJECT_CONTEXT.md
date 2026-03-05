# 椤圭洰 AI 涓婁笅鏂囪鏄庯紙CB-Settlement / 璺ㄥ鐢靛晢璐㈠姟绯荤粺锛?
## 1. 椤圭洰鍦ㄥ仛浠€涔?
杩欐槸涓€涓法澧冪數鍟嗚储鍔℃牳绠楅」鐩紝鐩爣鏄妸鍒嗘暎鐨勫骞冲彴鏀跺叆璐﹀崟鍜屽浠撳簱鎴愭湰璐﹀崟缁熶竴瑙ｆ瀽鍚庡叆搴擄紝褰㈡垚鍙煡璇€佸彲瀵煎嚭鐨勫埄娑︽暟鎹€?
鏍稿績涓氬姟鍏紡鏄細

`鍒╂鼎 = 鏀跺叆 - 鏀嚭锛堜粨搴?灞ョ害鎴愭湰锛塦

鍏朵腑鎸夋湀浠?`year_month` 鍜屽竵绉?`currency` 缁村害鍒嗗埆璁＄畻锛岄伩鍏嶅甯佺鐩存帴娣风畻銆?
## 2. 褰撳墠宸插疄鐜颁粈涔?
- 宸插疄鐜板骞冲彴鏀跺叆瑙ｆ瀽骞跺叆搴擄紙Amazon / Temu / SHEIN / AliExpress锛夈€?- 宸插疄鐜板浠撳簱鎴愭湰瑙ｆ瀽骞跺叆搴擄紙鍚笂娴疯揣鐩樹笓鐢ㄨВ鏋?+ 閫氱敤浠撳簱瑙ｆ瀽鍣ㄤ綋绯伙級銆?- 宸插疄鐜颁笂浼犲悗鑷姩瑙﹀彂鍒╂鼎閲嶇畻锛堝彈褰卞搷鏈堜唤鑷姩鏇存柊 `profit_summary`锛夈€?- 宸插疄鐜?Web 绔笂浼犮€佹姤琛ㄦ煡鐪嬨€佺粺璁°€丒xcel 瀵煎嚭銆丄I 鍒嗘瀽鍏ュ彛銆?- 宸插疄鐜扮櫥褰曢壌鏉冿紙榛樿绠＄悊鍛樿嚜鍔ㄥ垱寤猴細`admin / admin123`锛夈€?- 宸插疄鐜版壒閲忎笂浼犫€滀繚瀛?+ 瑙ｆ瀽 + 鍏ュ簱鈥濓紙涓嶆槸鍙繚瀛樻枃浠讹級銆?- 宸插疄鐜颁粨搴撹嚜鍔ㄨ瘑鍒В鏋愶紙鐢ㄦ埛涓嶉€変粨搴撴椂灏濊瘯鑷姩璇嗗埆锛夈€?- 宸插疄鐜颁笂浼犲ぇ灏忛檺鍒朵笌 413 鍙嬪ソ鎻愮ず锛堝悗绔拰鍓嶇鍙岄噸鏍￠獙锛夈€?- 宸叉柊澧?Phase2 鏍囧噯鍖栨眹鎬诲鍏ュ叆鍙ｏ紙浠?`鏈堝害鏍哥畻鎶ヨ〃_Phase2.xlsx` 瀵煎叆鈥滅患鍚堟崯鐩婃瑙堚€濆埌 `profit_summary`锛夈€?
## 3. 椤圭洰缁撴瀯锛堜綘鏈€闇€瑕佺煡閬撶殑閮ㄥ垎锛?
- `web_app/`
- `web_app/app.py`锛欶lask 搴旂敤宸ュ巶銆佽摑鍥炬敞鍐屻€侀粯璁ょ鐞嗗憳鍒濆鍖栥€?13 閿欒澶勭悊銆?- `web_app/config.py`锛氭暟鎹簱涓庝笂浼犻檺鍒堕厤缃紙`UPLOAD_MAX_CONTENT_MB` 绛夛級銆?- `web_app/routes/`锛氶〉闈㈣矾鐢卞拰 API銆?- `web_app/routes/upload.py`锛氬崟鏂囦欢涓婁紶銆佷粨搴撲笂浼犮€佹壒閲忎笂浼犮€佽嚜鍔ㄨВ鏋愮瓥鐣ャ€?- `web_app/routes/report.py`锛氬埄娑?鏀跺叆/鎴愭湰鏌ヨ銆佺粺璁°€丒xcel 瀵煎嚭銆?- `web_app/routes/analysis.py`锛氳秼鍔垮垎鏋愩€佸紓甯告娴嬨€佹姤鍛婄敓鎴愩€侀棶绛旓紙LLM 鍙€夛紝澶辫触鏈夐檷绾э級銆?- `web_app/services/file_service.py`锛氬钩鍙?浠撳簱瑙ｆ瀽涓庤惤搴撴牳蹇冩湇鍔°€?- `web_app/services/profit_service.py`锛氬埄娑︽眹鎬昏绠楁湇鍔°€?- `web_app/models/`锛氭暟鎹簱妯″瀷锛堟敹鍏ャ€佹垚鏈€佸埄娑︺€佺敤鎴凤級銆?- `web_app/templates/`锛歐eb 椤甸潰妯℃澘锛堜笂浼犮€佹姤琛ㄣ€佸垎鏋愩€佺櫥褰曠瓑锛夈€?
- `src/`锛氬師鏈夎В鏋愪笌鏍哥畻鏍稿績搴擄紙CLI 涓?Web 鍏辩敤鐨?parser/calculator锛夈€?- `run_phase1_multiplatform.py`锛歅hase1 澶氬钩鍙版敹鍏ユ牳绠楄剼鏈€?- `run_phase2.py`锛歅hase2 鏀跺叆+浠撳簱鎴愭湰鏁村悎鏍哥畻鑴氭湰銆?- `data/`锛氳处鍗曞師濮嬫暟鎹洰褰曘€?- `output/`锛氱绾挎姤琛ㄨ緭鍑虹洰褰曘€?
## 4. 鏁版嵁妯″瀷涓庝笟鍔″彛寰?
### 4.1 鏀跺叆琛?`platform_revenue`

- 缁村害锛歚platform`, `store_id`, `store_name`, `year_month`, `currency`
- 鎸囨爣锛歚gross_sales`, `platform_fees`, `other_fees`, `net_settlement`, `transaction_count`
- 鍚?`source_file` 瀛楁锛岀敤浜庢枃浠剁骇骞傜瓑瑕嗙洊銆?
### 4.2 鎴愭湰琛?`warehouse_cost`

- 缁村害锛歚warehouse_name`, `warehouse_region`, `year_month`, `currency`
- 鎸囨爣锛歚shipping_cost`, `storage_cost`, `handling_cost`, `other_cost`, `total_cost`
- 鍚?`source_file` 瀛楁锛岀敤浜庢枃浠剁骇骞傜瓑瑕嗙洊銆?
### 4.3 鍒╂鼎姹囨€昏〃 `profit_summary`

- 缁村害锛歚year_month`, `currency`锛堝敮涓€绾︽潫锛?- 鎸囨爣锛歚total_revenue`, `total_cost`, `profit`, `profit_margin`, `store_count`, `platform_count`
- 璁＄畻瑙勫垯锛氭寜鏈堟寜甯佺鑱氬悎锛宍profit = total_revenue - total_cost`銆?
## 5. 鍏抽敭澶勭悊閾捐矾锛圵eb锛?
1. 鐢ㄦ埛涓婁紶璐﹀崟锛堝崟鏂囦欢鎴栨壒閲忥級銆?2. `upload.py` 鍋氭牸寮忋€佸ぇ灏忋€佹暟閲忔牎楠屽悗淇濆瓨鏂囦欢銆?3. `file_service.py` 璋冪敤瀵瑰簲瑙ｆ瀽鍣ㄨВ鏋愬苟鍐欏叆 `platform_revenue` / `warehouse_cost`銆?4. 鍐欏叆鍓嶆寜 `(涓氬姟缁村害 + source_file)` 鍒犻櫎鏃ф暟鎹紝瀹炵幇鍚屾簮鏂囦欢閲嶄紶瑕嗙洊銆?5. 鑷姩璋冪敤 `ProfitService.calculate_monthly_profit(...)` 閲嶇畻鍙楀奖鍝嶆湀浠姐€?6. 鍓嶇鎶ヨ〃椤?缁熻 API 璇诲彇 `profit_summary` + 鏄庣粏琛ㄥ睍绀恒€?
## 6. 浠撳簱鑷姩璇嗗埆璇存槑

- 鐢ㄦ埛鍦ㄤ粨搴撲笂浼?鎵归噺涓婁紶閲屼笉鎸囧畾浠撳簱鏃讹紝璧拌嚜鍔ㄨ瘑鍒€?- 鑷姩璇嗗埆鍏堟牴鎹墿灞曞悕鍜屾枃浠跺悕鍏抽敭璇嶆帓搴忓€欓€夎В鏋愬櫒锛屽啀閫愪釜灏濊瘯瑙ｆ瀽銆?- 鍛戒腑鍚庤嚜鍔ㄨ惤搴撳苟杩斿洖 `detected=true` + 璇嗗埆鍒扮殑 `warehouse_name`銆?- 浠撳簱鍊欓€夊垪琛ㄦ潵鑷В鏋愬櫒鍔ㄦ€佸彂鐜帮紝涓嶅啀鍐欐銆?
## 7. 涓婁紶鑳藉姏涓庨檺鍒讹紙褰撳墠榛樿锛?
- 鎬昏姹傚ぇ灏忎笂闄愶細`UPLOAD_MAX_CONTENT_MB=128`
- 鍗曟枃浠朵笂闄愶細`UPLOAD_SINGLE_FILE_MB=32`
- 鍗曟鎵归噺鏂囦欢鏁帮細`UPLOAD_BATCH_MAX_FILES=50`
- 鏀寔鎵╁睍鍚嶏細`.csv`, `.xlsx`, `.xls`, `.pdf`锛堜粨搴擄級
- 瓒呴檺鏃跺悗绔繑鍥?413 JSON锛屽墠绔篃浼氭彁鍓嶆牎楠屽苟鎻愮ず銆?
## 8. 涓昏 API锛堢粰 AI 璋冪敤/鑱旇皟鏃剁敤锛?
- 璁よ瘉锛?- `POST /auth/login`
- `GET /auth/logout`

- 涓婁紶锛?- `POST /api/upload/platform`
- `POST /api/upload/warehouse`
- `POST /api/upload/batch`锛堟敮鎸?`batch_type=auto|platform|warehouse`锛?- `POST /api/upload/phase2-summary`锛堜笂浼?Phase2 姹囨€昏〃骞跺鍏ュ埄娑︽眹鎬伙級

- 鎶ヨ〃锛?- `GET /api/report/monthly`
- `GET /api/report/revenue`
- `GET /api/report/cost`
- `GET /api/report/statistics`
- `POST /api/report/export/excel`

- 鍒嗘瀽锛?- `POST /api/analysis/trend`
- `POST /api/analysis/anomaly`
- `POST /api/analysis/report`
- `POST /api/analysis/qa`

## 9. 濡備綍杩愯锛圵eb锛?
1. 杩涘叆鐩綍锛歚cd web_app`
2. 瀹夎渚濊禆锛歚pip install -r requirements.txt`
3. 閰嶇疆鐜锛氬鍒?`.env.example` 涓?`.env`
4. 鍚姩锛歚python app.py`锛堟垨 Windows 浣跨敤 `start.bat`锛?5. 璁块棶锛歚http://localhost:5000`
6. 鐧诲綍锛歚admin / admin123`

## 10. 濡備綍鐞嗚В椤圭洰闃舵锛圕LI 涓?Web 鍏崇郴锛?
- Phase1 鑴氭湰锛氳仛鐒﹀骞冲彴鏀跺叆鏍哥畻銆?- Phase2 鑴氭湰锛氳仛鐒︹€滃钩鍙版敹鍏?脳 浠撳簱灞ョ害鎴愭湰鈥濇暣鍚堛€?- Web 绔細鎶?Phase1/Phase2 鐨勬牳蹇冭В鏋愬拰鏍哥畻鑳藉姏浜у搧鍖栵紝鏀寔鍦ㄧ嚎涓婁紶銆佸叆搴撱€佹姤琛ㄥ拰鍒嗘瀽銆?
## 11. 褰撳墠杈圭晫涓庢敞鎰忎簨椤?
- 鍒╂鼎鎸夊竵绉嶅垎鍒粺璁★紝涓嶅仛鑷姩姹囩巼缁熶竴鎹㈢畻鍚庣殑鎬诲埄娑︼紙閬垮厤娣峰竵璇樊锛夈€?- LLM 鍒嗘瀽鑳藉姏鏄彲閫夊寮猴紝瀵嗛挜涓嶅彲鐢ㄦ椂浼氶檷绾т负鍩虹鍝嶅簲銆?- 浠撳簱瑙ｆ瀽渚濊禆璐﹀崟鏍煎紡锛屽紓甯告牸寮忓彲鑳介渶瑕佽ˉ鍏?parser 瑙勫垯銆?- 鏁版嵁搴撻粯璁?SQLite锛坄finance.db`锛夛紝鍗曟満鍙敤锛岀敓浜у缓璁縼绉诲埌鏇寸ǔ鍋ユ暟鎹簱銆?
## 12. 瀵?AI 鍗忎綔鑰呯殑宸ヤ綔寤鸿

- 浼樺厛浠?`web_app/services/file_service.py` 鍜?`web_app/services/profit_service.py` 鐞嗚В鏍稿績涓氬姟閾捐矾銆?- 鏀瑰姩涓婁紶鎴栬В鏋愰€昏緫鏃讹紝蹇呴』楠岃瘉鈥滄槸鍚﹁惤搴?+ 鏄惁瑙﹀彂鍒╂鼎閲嶇畻鈥濄€?- 鏀瑰姩浠撳簱璇嗗埆閫昏緫鏃讹紝淇濇寔鑷姩璇嗗埆浼樺厛绾у彲瑙ｉ噴锛屼笉瑕佸啓姝诲崟涓€浠撳簱銆?- 娑夊強璐㈠姟鍙ｅ緞鏀瑰姩鏃讹紝鍏堢‘璁ゆ槸鍚︽寜鈥滄湀+甯佺鈥濈淮搴﹁绠楋紝閬垮厤璺ㄥ竵绉嶇洿鎺ョ浉鍔犮€?
