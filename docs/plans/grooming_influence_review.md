# MONO Grooming v0.3: review Influence / Overlap và lỗi "chân tóc không bám theo oval"

Session 150 (t150), 2026-12-08. Đo bằng hython trên bản sao `goat_try` (cảnh Goat anh thử v0.1.52, = t137 final:
76 lock, 11 lock vẽ, mọi lock Influence 0, All locks = Overlap + Max reach 6 cm, forehead / neck_03 vẽ = Compete +
Max reach 2.5). HEAD 6f4a63d (v0.1.52), frame rest, Region subdivisions 2 (95,456 ô skin). Sandbox
`E:/01 Dev/sandbox/claude/grooming/tests/t150_roots_oval/` (`py/measure.py`, `groom_roots.py`, `trace.py`,
`exp_zero.py`, `plot.py`; số trong `out/`, hình trong `pics/`). Không sửa code: chờ anh chọn hướng.

## 1. Lỗi anh báo: chân tóc lock vẽ không nằm trong oval gốc

Anh xác nhận: "shape" = oval gốc của lock vẽ, trên Goat v0.1.52.

**Không phải lỗi mới của v0.1.52.** Cùng cảnh, cùng thao tác, v0.1.49 / v0.1.51 / v0.1.52 cho số như nhau
(cảnh đã lưu: giống từng lock; vẽ thêm lock: 3,585 / 3,581 sợi, 98.4 / 98.3 % ngoài oval). Split lại toàn bộ cũng
ra y hệt split cục bộ (98bd026 không làm sai vùng).

Số trên cảnh đã lưu (gốc tóc của output Groom so với oval gốc của chính lock; "ngoài" = khoảng cách trong khung
oval > 1):

| lock | loại | sợi | ngoài oval | xa nhất (lần bán kính oval) | xa nhất từ gốc |
| --- | --- | ---: | ---: | ---: | ---: |
| forehead_03 | vẽ, Compete, I 0, reach 2.5 | 753 | 61 % | 2.4 | 2.6 cm |
| forehead_06 | vẽ | 753 | 59 % | 2.4 | 2.6 cm |
| forehead_01 | vẽ | 948 | 43 % | 2.8 | 2.7 cm |
| hair_neck_03a | vẽ | 907 | 39 % | 3.7 | 2.6 cm |
| hair_top_28d | vẽ, reach 3 | 7,855 | 5 % | 1.4 | 5.8 cm |
| hair_neck_09 | mesh, Overlap, I 0 | 581 | 94 % | 33 | 4.3 cm |

Vẽ thêm một lock (bản sao forehead_04 dời 1 cm, nhận mặc định All locks: Overlap, Influence 0, Max reach 6):
lock mới `main_01` có 3,581 sợi, **98 % gốc ngoài oval 2 × 0.6 cm, phủ cả vùng trán tới 6.2 cm** (hình 2, chấm
xanh nhạt). Đây chắc là cái anh thấy.

Hình (cùng HEAD, frame, cảnh):
- `pics/roots_in_oval_frame.png`: mỗi ô là một lock trong khung oval của nó (vòng vàng = oval; xanh trong, đỏ
  ngoài). Hàng trên: hiện tại. Hàng dưới: thử hướng A bên dưới.
- `pics/forehead_ovals.png`: vùng trán nhìn thẳng, viền = oval, chấm = gốc tóc cùng màu lock.

### Nguyên nhân (đo được)

Hai cái cộng lại:

1. **Influence dưới 1 nhả skin cho hàng xóm, kể cả hàng xóm cũng Influence 0.** Luật dưới 1 (pick (a),
   2026-12-06) chạy 3 bước: (1) chia như thể mọi lock Influence 1; (2) mỗi lock nhả phần ngoài (1 - Influence)
   độ sâu của nó, Influence 0 = nhả hết trừ oval; (3) phần nhả ra chia lại, chỉ bỏ lock đã nhả, **các lock khác
   vẫn được nâng lên 1** (`logic._shrink_again`). Khi mọi lock đều 0 thì skin ngoài oval không trống mà đổi chủ
   sang lock bên cạnh. Goat: 17,186 ô skin có chủ, chỉ 5,442 (31.7 %) nằm trong oval của chủ. forehead_03: 242 ô ở
   bước 1, còn 55 ô trong oval, nhưng giữ 123 ô (68 ô ngoài oval là skin forehead_02 / 04 nhả ra).
2. **Lock vẽ mới nhận Max reach của All locks (6 cm), còn các lock vẽ cũ bên cạnh để 2.5 cm.** Skin cách các gốc
   trán hơn 2.5 cm chỉ lock mới với tới, nên bước (3) đưa hết cho nó: main_01 có 4,159 ô ở bước 1, nhả còn 26 ô
   (oval), rồi nhận lại 630 ô người khác nhả. Max reach nằm ở Advanced, chỉ All locks thấy, nên anh không thấy
   lock cũ và lock mới khác nhau chỗ này.

Tooltip Influence hiện nói "Below 1 the lock gives up skin ... to its neighbours" và "0: all but its own root
area": code làm đúng câu đó, nhưng câu đó không nói được rằng khi hàng xóm cũng 0 thì Influence 0 không còn là
"chỉ oval". Vì vậy em xếp đây là chỗ thiết kế mơ hồ, không phải lỗi code, và không sửa khi anh chưa chọn.

### Thử nghiệm: Influence 0 = chỉ oval thật (monkeypatch, không commit)

Ở bước (3), lock Influence 0 không được nhận skin (như lock đã nhả). Cùng cảnh + main_01:

| | hiện tại | thử |
| --- | ---: | ---: |
| sợi cả groom | 402,477 | 226,851 (-44 %) |
| gốc ngoài oval của chính lock (cả groom) | 9.7 % | 3.7 % (lệch 1.1-1.7 bán kính: cỡ ô skin) |
| ô skin có chủ trong oval | 31.7 % | 100 % |
| forehead_03 / forehead_04 | 603 / 900 sợi | 325 / 538 |
| main_01 (vẽ mới) | 3,581 sợi, 98 % ngoài | 81 sợi, 26 % ngoài, xa nhất 1.0 cm |
| hair_neck_09 (mesh) | 581, 94 % ngoài | 17 |

Gốc tóc bám oval, nhưng giữa các oval thành trọc và số sợi tụt mạnh (số sợi = density x diện tích skin có chủ;
oval nhỏ hơn diện tích cũ). Nên đây là đổi look, anh phải chọn.

## 2. Mỗi lock lấy skin thế nào (bản dễ hiểu)

Theo thứ tự network chạy, cho mỗi ô skin:

1. **Oval gốc** (Width × Depth ở handle gốc, xoay theo tilt; `logic.root_oval`). Ô nằm trong oval của lock nào thì
   luôn là của lock đó (nhiều oval chồng nhau thì chia nhau). Lock width × / depth × và Width / Depth của lock vẽ
   đổi oval, tức là đổi luôn vùng skin.
2. **Compete (chia)**: ô ngoài mọi oval về lock có "khoảng cách tính bằng số oval / Influence" nhỏ nhất, nhưng chỉ
   trong số lock **có mesh nằm trên ô đó** (mesh limit: mesh của nó cách skin không quá mesh gần nhất + 0.1 cm,
   `REGION_MESH_OVER_CM`) và không xa quá 10 lần oval (`REGION_WEIGHT_OVALS`, ẩn). Ô không lock nào qua được: về
   lock có mesh gần nhất (Influence > 0), không có thì về gốc gần nhất.
3. **Influence** (0-3, một thanh trượt, ba đơn vị khác nhau):
   - đúng 1: như bước 2;
   - dưới 1: tính như 1, rồi nhả phần rìa = (1 - Influence) x độ sâu vùng, nhả cho hàng xóm (mục 1 ở trên);
   - trên 1: được vượt mesh limit, lấn sang skin dưới mesh hàng xóm trong (Influence - 1) x 10 cm đo dọc skin
     (`INFLUENCE_BAND_CM`).
4. **Max reach** (cm, đường thẳng từ gốc, mặc định 25, chỉ All locks › Advanced): ngoài khoảng đó không bao giờ là
   của lock, bất kể luật nào. Không cắt oval.
5. **Influence mode Overlap**: lock vẫn chia skin như Compete, rồi **thêm** chính nó vào các ô trong oval hoặc dưới
   mesh của nó (mesh limit) trong Max reach, chỉ ở chỗ Influence > 0; nó dùng chung ô, không lấy. Influence 0 +
   Overlap = chỉ thêm ở oval.
6. **Influence layers** (lớp Influence, con paint / fill trên nền trắng): nhân Influence theo từng ô, không tác dụng
   trong oval. Mỗi lần sửa lớp thì chia lại các lock dưới lớp đó.
7. **Mật độ**: sợi mỗi lock = density x max(phần skin của nó, tiết diện của nó). Ô nhiều chủ chia đều (`share`);
   ô có lock Overlap thêm vào chia theo Influence (`owner_weight` -> `share_w`: 1 và 1 nửa mỗi bên, 1 và 0.5 là
   2/3 và 1/3, cả hai 0 thì chia đều).

Ẩn trong code (artist không thấy): mesh limit 0.1 cm, 10 lần oval, dải 10 cm mỗi đơn vị Influence trên 1, luật dự
phòng (mesh gần nhất / gốc gần nhất), Region subdivisions đổi kết quả chia.

## 3. Panel: cái artist thấy và chỗ chồng chéo

| Ở đâu | Cái | Tác động lên skin |
| --- | --- | --- |
| Properties (lock / group / All) | Influence | 3 nghĩa theo khoảng (<1, =1, >1), đơn vị khác nhau |
| Properties | Influence mode: Compete / Overlap | Overlap chỉ có nghĩa khi Influence > 0 (ngoài oval) |
| All locks › Advanced | Max reach | lock / group giữ giá trị riêng nhưng không thấy trên hàng của nó |
| Properties | Lock width × / depth ×, Width / Depth (lock vẽ) | đổi oval nên đổi vùng skin, không ai ngờ |
| Lớp | Influence layer (paint / fill) | nhân Influence theo ô |
| Properties | Density | chia theo share hoặc owner_weight |
| Node | Region subdivisions, Update regions | đổi lưới skin, đổi kết quả chia |

Khó đoán, xếp theo mức gây rối (số trên Goat ở trên):

1. Influence 0 nghe như "chỉ oval" nhưng chỉ đúng khi hàng xóm >= 1. Goat để mọi lock 0: 68 % skin có chủ nằm
   ngoài oval của chủ.
2. Một thanh Influence gánh ba luật (độ sâu tỉ lệ / mesh limit / dải cm). Kéo từ 0.9 lên 1.1 đổi cả luật.
3. Max reach quyết định ai lấy skin trống, nhưng giá trị riêng của lock bị giấu (forehead 2.5, lock mới 6).
4. Overlap + Influence 0 gần như bằng Compete; Overlap + Influence > 0 thì Influence lại thành trọng số mật độ.
   Một cái menu đổi nghĩa của thanh kia.
5. Lock vẽ mới nhận Overlap / Influence / Max reach của All locks, vốn chỉnh cho lock mesh.
6. Sửa Width / Depth của lock là sửa vùng skin; panel không nói.
7. Lớp Influence chỉ hạ được Influence, không nâng được (mục 3b): với lock Influence 0, sơn gì cũng không đổi gì.

### 3b. Lớp Influence (paint / fill trên skin)

Cách chạy hôm nay (`grooming_masks.influence_of`, `influence_by_prim`): kết quả lớp = các lớp paint / fill con chồng
trên nền trắng, kẹp vào 0..1, rồi qua opacity; mỗi ô skin lấy trung bình các góc. Influence thật của lock ở ô đó =
Influence của lock x tích các lớp phủ lên lock. Không tác dụng trong oval. Vì kẹp 0..1 nên lớp chỉ **hạ** Influence;
muốn lớp làm lock lan rộng thì phải đặt Influence trên 1 trước.

Đo trên goat_try (HEAD 6f4a63d, rest; `py/exp_layer.py`, kết quả lớp gán thẳng vào split như `influence_by_prim`
trả về, cho forehead_03 (lock vẽ) và hair_top_10 (lock mesh), số ô = ô có chủ / ô trong oval):

- Cảnh **không có lớp Influence nào** (chỉ lớp density nền).
- Influence 0, lớp 0.5 hoặc 0 khắp nơi: **0 ô đổi chủ**. Đúng như anh đoán: 0 nhân gì cũng ra 0.
- Influence 1, lớp 0.5: 153 ô đổi chủ, forehead_03 337 -> 202 ô (55 trong oval), hair_top_10 không đổi (618).
- Influence 1, lớp 0 (đen): 505 ô đổi chủ, forehead_03 337 -> 149, hair_top_10 618 -> 301: ra **đúng bằng để
  Influence 0**. Tức là sơn đen cũng vướng lỗi ở mục 1: skin nhả ra chạy sang hàng xóm, không bỏ trống, nên lớp
  Influence không dùng được để "cắt chỗ không mọc".

Nên với Goat (mọi lock 0) lớp Influence hiện vô dụng; artist muốn dùng phải nâng lock lên 1 rồi sơn tối chỗ muốn
lock rút lại.

## 4. Cách làm gọn (anh chọn; mockup làm sau khi anh chọn hướng có đổi UI)

**A. Sửa nghĩa Influence 0 = chỉ oval, không đổi UI.** Bước (3) không giao skin cho lock Influence 0 (đã thử ở
trên). Dưới 1 giữ luật nhả dần.
- Được: đúng như tên gọi; gốc tóc bám oval (100 % ô trong oval); ít code, có test thuần logic.
- Mất: cảnh để mọi lock 0 (Goat) thành trọc giữa các oval, sợi 402k -> 227k: phải chỉnh lại (nâng Influence vài
  lock nền, hay tăng density). Cảnh cũ đổi look khi Update regions.

**B. Tách Influence thành hai thứ rõ ràng + gộp Overlap vào.** Mỗi lock một menu "Gốc tóc mọc ở":
`Chỉ oval` / `Dưới mesh của nó` (= Influence 1 hôm nay) / `Lan rộng` (thêm thanh "Lan thêm, cm" = dải trên 1);
một ô tick "Mọc chồng lên lock khác" (= Overlap) với thanh "Chia mật độ" (trọng số owner_weight). Max reach hiện
trên hàng lock khi lock có giá trị riêng. Luật nhả dần dưới 1 bỏ (hoặc thành "Thu nhỏ vùng, %").
- Được: mỗi điều khiển một nghĩa, một đơn vị; Overlap không đổi nghĩa thanh khác; dễ dạy cho artist.
- Mất: đổi panel và dữ liệu (đọc giá trị cũ sang menu mới: 0 -> Chỉ oval, 1 -> Dưới mesh, >1 -> Lan rộng; 0 < x < 1
  không có chỗ đúng), nhiều việc nhất (model, controller, UI, test, accept), cần mockup.

**C. Giữ luật, sửa chỗ dễ vấp.** (1) Lock vẽ mới mặc định Compete + Influence 1 + Max reach bằng lock bên cạnh,
không nhận của All locks; (2) Max reach của lock / group hiện trên hàng khi có giá trị riêng; (3) tooltip Influence
nói rõ "0 chỉ là oval khi hàng xóm cũng nhả được"; (4) panel thêm dòng "x % gốc ngoài oval" cho lock đang chọn.
- Được: không đổi look cảnh cũ; lock vẽ mới hết phủ trán (main_01 sẽ như forehead_xx); ít rủi ro, ra v0.3.x nhanh.
- Mất: Influence vẫn ba nghĩa; Goat để mọi lock 0 vẫn có gốc ngoài oval (forehead_03 61 %).

**Lớp Influence trong từng hướng:**

- **A**: vẫn nhân. Sơn đen = Influence 0 tại đó, và nhờ A thì skin đó thật sự trống (không ai Influence 0 nhận nó),
  nên lớp thành cách "khoét" vùng của lock theo nét sơn. Vẫn chỉ hạ được; lock Influence 0 sơn gì cũng không đổi
  (nó đã là chỉ oval). Artist: để lock 1, sơn tối chỗ không muốn lock đó mọc.
- **B**: không còn thanh Influence để nhân, nên lớp đổi nghĩa thành **mặt nạ "chỗ gốc được mọc"** của lock / group:
  trắng = mọc theo menu của lock, đen = không mọc (trừ oval), xám = mật độ ở đó giảm theo (đọc như density, không
  dời biên). Với "Lan rộng" có thể cho lớp trắng kéo dài phần lan (thay thanh cm bằng vùng sơn). Artist: chọn lock,
  sơn vùng được phép, không cần hiểu tích số.
- **C**: giữ như hôm nay (nhân, chỉ hạ). Thêm: panel báo khi lớp phủ lên lock Influence 0 ("lớp này không tác dụng:
  lock đang Influence 0"), và tooltip lớp nói lớp chỉ hạ được.

**Có nên gộp vào đề xuất không:** có, nhưng nhỏ. Với C cho v0.3.x chỉ thêm dòng báo + tooltip (không đổi kết quả).
Lớp chỉ thật sự có ích sau A (sơn đen thì trống thật) hoặc B (mặt nạ vùng mọc); nên chuyển nghĩa lớp đi cùng A/B ở
v0.4, không làm riêng. Nếu chọn B thì lớp density và lớp "chỗ được mọc" nên cùng một kiểu sơn trong panel.

Em đề xuất **C ngay cho v0.3.x** (sửa đúng cái anh vấp: lock vẽ mới phủ trán), rồi **A hoặc B cho v0.4** khi anh
muốn Influence 0 thật sự là "chỉ oval".

## 4b. Anh chọn (2026-12-08): C cho v0.3.x, rồi "Territory" cho v0.4

**C đã làm** (t152, nhánh của 098, cùng bản với 099 "chỉ cần scalp"): lock vẽ / duplicate / paste mới nhận
Influence Mode, Influence và Max reach của lock gần gốc nhất cùng group, không có thì lock gần nhất bất kỳ
(`logic.drawn_neighbour`, `new_drawn_overrides`; chỉ ghi khi khác giá trị thừa hưởng). Bản đầu ép Compete +
Influence 1: trán ổn nhưng lock vẽ trên đỉnh (cạnh hair_top_10, các lock ở 0) nhận hết skin hàng xóm nhả ra, 8,999
sợi, 99 % ngoài oval; lead đổi sang "lấy cách mọc của lock bên cạnh". Max reach riêng hiện trên hàng lock / group; tooltip Influence; lớp Influence báo
"No effect on ..." với lock Influence 0; dòng "Outside root area" (`adapter.outside_oval`, phần skin của lock ngoài
oval, gần bằng phần gốc tóc ngoài oval).

Đo (goat_try, frame rest, hython; vẽ như t150; "không vẽ" là cùng bản này):

| Lock vẽ | Sợi trước t152 | ép Compete + 1 | bản giao | % gốc ngoài oval | xa nhất | hàng xóm mất |
|---|---|---|---|---|---|---|
| trán, cạnh forehead_04 (nhận Compete, 0, 2.5 cm) | 3,581 | 1,252 | 1,226 | 96 % | 2.63 cm | forehead_03 / 04 / 05: -153 / -100 / -156 |
| đỉnh, cạnh hair_top_10 (thừa hưởng All locks: không ghi gì) | 6,165 | 8,999 | 6,165 | 99 % | 6.29 cm | hair_top_10 -1,667; hair_top_40 +1,528 |

Lock trên đỉnh giống hệt bản trước (hàng xóm của nó không có giá trị riêng). 96-99 % gốc ngoài oval là luật dưới 1
(mục 1), C không sửa nó; dòng Outside root area cho artist thấy.

Dòng "Outside root area" đếm skin, không đếm gốc: forehead_03 64 % skin ngoài oval, 51 % gốc (gốc đầu lock và
dưới mesh nổi không rải đều theo skin). Đọc 0.02 s một lock trên Goat, 0.10 s lần đầu trên Helen v01.

## 5. Territory (thiết kế cho v0.4, chưa code)

Ý anh: **lớp Territory thay lớp Influence.** Mặt nạ theo ô skin như lớp density: trắng = lock được mọc, đen = không
(lock khác mọc vào được), xám = giành yếu hơn. Thông số trên lớp: **Strength** (= Influence, nhân mặt nạ), **Spread**
cm (gộp Max reach và dải lan trên 1), **Take / Share** (gộp Compete / Overlap). Lock không nằm dưới lớp nào: chỉ oval
+ Spread, Take, Strength 1. Bỏ: thanh Influence ba nghĩa, menu Overlap riêng, Max reach trong Advanced, luật nhả dưới 1.
Lớp density giữ nguyên (đen = trọc).

Ba mockup (panel dock 400 px, scale 1; file `t152_new_drawn/mockups/territory.html` trong sandbox):

- **A, lớp giữ luật**: Strength / Spread / Take-Share nằm trên lớp Territory (như D và opacity của lớp density);
  hàng lock không có gì. Ít điều khiển nhất; một lớp cho cả group thì mọi lock cùng một Spread; lock cần riêng thì
  cần lớp riêng.
- **B, lock giữ tầm lan, lớp chỉ là mặt nạ**: Spread và Take / Share là setting của lock (thừa hưởng All locks ->
  group -> lock như Density); lớp Territory chỉ có mặt nạ và Strength. Lớp của group và Spread riêng từng lock đi
  cùng nhau.
- **C, sơn vùng của lock đang chọn**: view "Color by Territory" tô vùng từng lock và viền oval; chọn lock rồi Paint
  tự tạo (một lần) lớp Territory của nó; thanh dưới cây có Spread / Strength / Take-Share của lock đó. Trực tiếp
  nhất, nhiều lớp nhỏ, việc build lớn nhất (view + state mới).

**Anh chọn (2026-12-08, "tôi cần tốt nhất"): D = B + C**, mockup D trong cùng file. Spread và Take / Share là setting
của lock, thừa hưởng All locks -> group -> lock như Density (B); lớp Territory là mặt nạ + Strength, nằm dưới hàng lock
hoặc group của nó, gập lại như lớp density. Từ C: view "Color by Territory" (vùng từng lock và viền oval, luôn xem
được), và Paint theo lựa chọn: chọn lock thì tạo (một lần) rồi sơn lớp của lock, chọn group thì lớp của group.
Không có lớp nào: chỉ oval + Spread, Take, Strength 1. Đây là bản làm lâu nhất (setting mới, view mới, Paint nối với
lựa chọn); v0.4, chưa code. Câu hỏi Spread cm riêng mỗi lock: D trả lời có (thừa hưởng, lock đặt riêng được).

**Đọc cảnh cũ sang:**
- Influence 1, Compete: không lớp, Take, Spread = Max reach của nó.
- Influence trên 1: Strength = Influence, Spread = (Influence - 1) x 10 cm (dải hôm nay), không quá Max reach.
- Overlap: Share.
- Influence giữa 0 và 1 (Goat: cả 80 lock ở 0): không công thức nào cho cùng vùng skin (hôm nay skin nhả ra đổi
  chủ). Đề xuất: khi mở cảnh, **nướng split hiện tại thành một lớp Territory mỗi group** (trắng chỗ lock của group
  đang mọc, đen chỗ khác), regions giữ byte-equal; artist sơn lại sau. Dòng trạng thái báo "Influence converted to
  Territory layers".
- Lớp Influence cũ: mặt nạ của nó thành mặt nạ lớp Territory x Strength.

**Câu hỏi cho anh:** một lớp Territory cho cả group thì mỗi lock có cần Spread cm riêng không (B, C: có; A: một giá
trị cho cả lớp)?

## Chưa kiểm

- Cảnh mới hơn mà anh thấy lỗi (anh chưa lưu; `goat_try.hiplc` vẫn là bản 19:52 ngày 2026-12-07): em tái hiện bằng
  cách vẽ lock qua adapter, không qua chuột trong GUI.
- Không mở GUI, không flipbook viewport: hình là biểu đồ từ gốc tóc của output Groom (hython + matplotlib).
- Thử nghiệm A chỉ là monkeypatch trong hython; chưa có test, chưa đo trên Helen, chưa đo Influence giữa 0 và 1.
- Chỉ frame rest; chưa xem shot deform.
