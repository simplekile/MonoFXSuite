# MONO Grooming: Territory (thay Influence / Overlap / Max reach)

Thiết kế anh chọn: D = B + C (review `docs/plans/grooming_influence_review.md` mục 5, mockup
`sandbox/.../t152_new_drawn/mockups/territory.html` cột D; anh: "tôi cần tốt nhất", 2026-12-08). Lead 077 giao build
ngay trên nhánh của 098 (sau 5781f6f), không chờ release. Không push / PR khi chưa hỏi.

## Việc

| Việc | Nội dung | Xong khi | Trạng thái |
|---|---|---|---|
| W0 Spike luật | Luật Territory thuần numpy trong `logic` (mục "Luật"), nướng split cũ thành mặt nạ, đo trên Goat / Helen | số sợi từng lock, % gốc ngoài oval, thời gian; quyết câu hỏi Q1-Q3 | ○ |
| W1 Model + logic | Setting `spread_cm`, `territory_mode`; lớp `territory` (Strength); schema mới + đọc cảnh cũ; `region_owners` / local update theo luật mới; pytest | pytest pass; luật cũ chỉ còn ở đường đọc cảnh cũ | ○ |
| W2 Adapter + network | `_split_parts` đọc mặt nạ Territory; local update; thuộc tính cho Color by Territory; Paint theo lựa chọn (`grooming_masks`); accept bước mới | accept `--only` bước mới pass; Goat / Helen mở ra giống look (số sợi trước / sau) | ○ |
| W3 Panel | Hàng setting Spread / Take-Share; lớp Territory dưới hàng lock / group; view Color by Territory; nút Paint theo lựa chọn; bỏ Influence, menu Overlap, Max reach Advanced | grab offscreen 400 / 760 / 1100, contrast, checklist dcc-panel-design | ○ |
| W4 Kiểm | GUI trên màn phụ (vẽ lock, sơn vùng lock, sơn vùng group), flipbook, grooming-check, accept các bước bị đụng | báo số + hình cho anh | ○ |

## Luật (bản đề xuất, W0 đo rồi chốt)

Trên mỗi ô skin p của group của lock L:

1. **Oval**: p trong oval gốc của L (`oval_distance <= 1`) -> luôn là của L, như hôm nay.
2. **Mặt nạ**: m_L(p) = tích kết quả các lớp Territory đang bật áp lên L (lớp của chính L, của group, của All
   locks; chưa sơn = trắng = 1). m = 0: L không mọc ở p (lock khác vào được).
3. **Tầm lan**: L chỉ với tới p trong `spread_cm` của L, đo dọc skin từ oval của L (đi trên `Adjacency` như
   `band_geodesic` hôm nay, không phải đường thẳng).
4. **Giành chỗ (Take)**: trong các lock với tới p, p thuộc lock có d / (Strength x m) nhỏ nhất (d trong khung oval,
   như luật weighted hôm nay). Xám = giành yếu hơn.
5. **Mọc chồng (Share)**: lock Share được thêm vào p nếu với tới và m > 0; mật độ chia theo Strength x m
   (`owner_weight` / `share_w` hôm nay).
6. Ô không lock nào với tới: trọc (giống Max reach hôm nay). Lớp density giữ nguyên (đen = trọc).

Bỏ: thanh Influence (3 nghĩa), menu Influence Mode, Max reach trong Advanced, luật nhả dưới 1 (`_shrink_*`).

## Câu hỏi cần chốt (W0 đo để trả lời)

- **Q1, lock mesh không dưới lớp nào**: anh mô tả "chỉ oval + lan cm". Hôm nay lock mesh lấy skin chủ yếu theo
  "mesh của nó nằm trên skin" (mesh limit). Chia theo khoảng cách gốc đơn thuần đã từng làm fringe Helen hỏng: 19/61
  lock trọc, 59 % gốc nằm dưới mesh lock khác. Đề xuất (tốt nhất): lock mesh có **vùng tự động** = chỗ mesh của nó
  nằm trên skin (như hôm nay), coi như một lớp trắng sẵn; lớp Territory sơn lên trên để sửa. Lock vẽ (không mesh):
  oval + Spread. W0 đo cả hai cách trên Helen và Goat.
- **Q2, Spread mặc định**: đề xuất 2.5 cm cho lock vẽ (như forehead Goat), lock mesh không giới hạn trong vùng tự
  động của nó + Spread ngoài vùng đó. W0 đo.
- **Q3, Strength khi nhiều lớp**: nhân Strength của các lớp, hay lấy lớp gần nhất (lock > group > All)? Đề xuất
  nhân, như mặt nạ.

## Đọc cảnh cũ

- Influence 1, Compete: Take, Strength 1, Spread = Max reach của nó.
- Influence trên 1: Strength = Influence, Spread = (Influence - 1) x 10 cm, không quá Max reach.
- Overlap: Share.
- Influence giữa 0 và 1 (Goat: cả 80 lock ở 0): không công thức nào ra cùng vùng. Cách đọc: nướng split đang lưu
  (frozen regions) thành **một lớp Territory mỗi lock** (trắng ở ô nó đang có, đen chỗ khác), Spread = Max reach.
  Vì ô của mỗi lock đã là ô nó thắng, chia lại theo luật mới ra cùng chủ: regions mong byte-equal. Ô chia chung
  (Overlap) -> lock Share. W0 kiểm byte-equal và báo số sợi trước / sau trên Goat.
- Lớp Influence cũ: mặt nạ thành mặt nạ lớp Territory, Strength 1.
- Dòng trạng thái khi mở: "Influence converted to Territory layers (N locks)". Cảnh không có gì khác 1 / Compete
  thì không tạo lớp nào.

## Kiểm

pytest (logic thuần trước), accept `--only` bước bị đụng, GUI trên màn phụ (khoá `gui.lock`), hình từ flipbook /
offscreen. Byte-equal: không có; luật đổi. Thay vào đó: cảnh cũ đọc sang giữ regions (Goat, Helen v01 / edited),
số sợi từng lock trước / sau.

## W0 kết quả (session t153, 2026-12-08)

HEAD 73d84b6 (code = 5781f6f), hython, frame rest, Region subdivisions 2 (Goat 95,456 ô skin, Helen 24,320). Không sửa
code sản phẩm: luật viết lại trong sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t153_territory/` (`py/terr.py` luật,
`py/spike.py` / `spike2.py` đo, `py/timing.py` bản thử update cục bộ, `py/plot_def.py` hình; số trong `out/`, hình
trong `pics/`). Cảnh: bản sao `goat_try`, `helen_v01`, `helen_edited` (từ t152), mở trong bộ nhớ, không lưu đè.
"Hôm nay" của Goat = split đã lưu (= Update regions bây giờ, 0 ô khác); của Helen = Update regions bây giờ (split
đã lưu của helen_v01 không có `region_rule`, của helen_edited làm trước luật oval: khác 20,505 / 9,986 ô).

### Q1 anh chốt (qua lead 077): mặc định = đúng shape, Spread 0, chồng nhau thì Share

Lãnh thổ mặc định của lock = shape của nó trên skin: lock mesh = oval gốc + chỗ mesh của nó nằm trên skin (mesh
limit hôm nay: trong 0.1 cm của mesh gần nhất); lock vẽ = oval. Spread 0. Mọi chỗ chồng: Share (chia mật độ đều).
Không lock nào phủ: trọc.

| | Goat hôm nay | Goat mặc định mới | Helen edited hôm nay | Helen edited mới | Helen v01 hôm nay | Helen v01 mới |
|---|---:|---:|---:|---:|---:|---:|
| skin các group có lock, cm² | 6,348 | | 636.4 | | 636.4 | |
| có chủ, cm² | 1,780 | 5,853 | 636.4 | 635.0 | 636.4 | 636.4 |
| trọc, cm² | 4,568 | 495 | 0 | 1.4 (26 ô) | 0 | 0 |
| chồng (2+ lock), cm² / ô | 212.5 / 1,724 | 1,069 / 18,893 | 73.7 / 1,391 | 162.8 / 9,603 | 72.9 / 1,376 | 159.8 / 9,552 |
| skin có chủ ngoài shape của chủ | 59 % | 0 % | 0.5 % | 0 % | 0 % | 0 % |
| sợi cả groom | 399,302 | 1,491,187 | 99,925 | 99,957 | 99,927 | 100,155 |
| sợi / lock, mới chia hôm nay: trung vị (min-max) | | 1.45 (0.07-18.3) | | 1.00 (0.12-1.41) | | 1.00 (0.72-1.38) |
| lock trong 0.8-1.25 lần | | 10 / 76 | | 56 / 62 | | 55 / 61 |

- **Helen gần như không đổi**: 56 / 62 lock trong ±25 % sợi; tổng sợi của Helen gần như cố định ở mọi biến thể (~99.9k),
  phân bố mới là cái đổi. Lệch nhiều nhất: hair_back_13 +41 %, hair_back_05 -21 %, và lock vẽ `drawn_01` 538 -> 64
  (chỉ còn oval; hôm nay nó lấy skin bằng luật dự phòng).
- **Goat đổi mạnh theo hướng NHIỀU tóc hơn, không trọc hơn**: mesh của các lock Goat phủ gần hết thân (5,853 / 6,348
  cm²); Goat hôm nay để mọi lock Influence 0 nên chỉ mọc quanh oval. hair_neck_20 13,093 -> 220,996 sợi, hair_neck_06
  6,089 -> 111,459; lock vẽ trán còn oval: forehead_03 753 -> 325. Hình: `pics/goat_default_vs_today.png`,
  `pics/helen_edited_default_vs_today.png` (xám trọc, màu một lock, trắng 2+ lock). Cảnh Goat cũ không bị đổi nhờ bake
  (dưới); chỉ cảnh mới dựng kiểu Goat mới mọc theo mesh.
- Cách (b) "chỉ oval + Spread" (đo trước khi chốt) làm hỏng Helen như đã biết: Spread 2.5 cm trọc 3,245 / 24,320 ô,
  trung bình mỗi lock 74 % skin của nó nằm dưới mesh lock khác (hôm nay 35 %), sợi 99.9k -> 56.6k. Không dùng.

### Đọc cảnh cũ: bake owners (sửa lại dòng của plan)

- Bake = mỗi lock một lớp Territory trắng đúng ở các ô nó đang có trong split đã lưu, đen chỗ khác; lock có ô chung
  -> Share. **Spread phải để không giới hạn**, không phải Max reach: Spread đo dọc skin từ oval, Max reach đo đường
  thẳng từ gốc, nên Spread = Max reach mất 1,942 ô của Goat. Với Spread không giới hạn (mặt nạ đã giới hạn vùng):
  Goat 0 / 95,456 ô khác tập chủ, 399,302 sợi như cũ, cook trúng cache lock (0.2 s: khoá từng lock không đổi).
  Thứ tự owner trong list khác ở 555 ô (`lock_owner` = owner đầu, chỉ đổi màu Color by / khoá bảng vùng, không đổi sợi).
  Thời gian bake: 1.0 s Goat, 0.2 s Helen.
- Trên split làm trước luật oval (helen_edited) bake lệch 28 ô: ô nằm trong oval của một lock mà split cũ không cho nó;
  luật mới luôn cho oval. Split làm bằng luật hôm nay thì không lệch.
- Cảnh toàn Influence 1 Compete (Helen) mà không bake: Take + Spread 0 + vùng mesh cho ra split khác Update regions
  hôm nay 544 / 24,320 ô (helen_edited) / 473 (helen_v01), 26 ô trọc: các ô luật hôm nay giao bằng luật dự phòng (quá 10
  lần oval, mesh gần nhất). Đề xuất: bake mọi cảnh có split theo luật hiện tại (giữ đúng look); cảnh có split cũ hơn
  (không `region_rule`, như helen_v01) vốn đã "out of date", Update regions theo luật mới.

### Độ trễ khi sửa lock (bản thử update cục bộ theo luật mặc định)

Bản thử (`py/timing.py`, thay `update_regions`): split lưu thêm trên node mỗi ô các lock có shape phủ nó (point int
array) và mỗi lock gốc + oval lúc split (detail). Sửa lock L: lock đổi = L + lock có gốc / oval khác bản lưu; ô tính
lại = ô shape cũ của chúng (đọc từ node) + ô shape mới. Không cần split cũ trong bộ nhớ. Shape của lock khác chỉ đổi
ở chỗ mesh của L là gần nhất (cũ hoặc mới), nằm trong hai tập đó, nên kết quả đúng như tính toàn skin: **0 ô lệch** sau
mọi lần sửa (so với luật đầy đủ). Đường panel headless như t148 (controller, set_value / set_points / draw_lock),
trung vị 5 lần, hython:

| thao tác | Goat hôm nay | Goat mới | Helen edited hôm nay | Helen edited mới |
|---|---:|---:|---:|---:|
| Width (lock mesh) | 0.97 s | 0.42 s | 0.28 s | 0.19 s |
| kéo handle giữa (lock mesh) | 1.24 s | 0.59 s | 0.40 s | 0.32 s |
| kéo handle (lock vẽ) | 1.15 s | 0.60 s | 0.35 s | 0.28 s |
| vẽ lock mới (rồi undo) | 2.00 s | 0.46 s | 0.41 s | 0.24 s |
| lần sửa vùng đầu sau khi mở | 8.19 s | 2.51 s | 2.47 s | 0.97 s |

Phần vùng của Goat: Width 0.66 -> 0.10 s (ô tính lại 16,570 -> 49), handle 0.93 -> 0.22 s; còn lại là cook (~0.3 s).
**Chỗ vẫn tính toàn skin**: (1) lần sửa đầu: `region_mesh` đo khoảng cách mesh của MỌI lock tới skin (Goat 1.44 s,
Helen 0.48 s), vì bản đo trước chỉ giữ trong bộ nhớ; muốn bỏ thì lưu khoảng cách mesh theo lock trên node hoặc đo chỉ
lock đổi; (2) khoảng cách mesh gần nhất mỗi ô (`minimum.reduceat` trên mọi mục, ~0.01 s); (3) đọc danh sách shape mỗi ô
(0.007 s Goat); (4) mở cảnh cũ lần đầu: một lần tính toàn bộ + bake (3.9 s Goat, 1.0 s Helen, một lần rồi lưu).
Chưa đo: lock có Spread > 0 (đi dọc skin: Dijkstra Python, Goat 2.5 cm cả 76 lock 0.6-0.9 s toàn skin; một lock chỉ vùng
của nó), Take có mặt nạ, GUI thật.

### Q2, Q3

- Q2: theo Q1 anh chốt, Spread mặc định 0 cho mọi lock. Số tham khảo (Goat, lock mesh Spread 0, chỉ lock vẽ lan):
  lock vẽ Spread 1 / 2.5 / 4 cm: trọc 15,888 / 14,534 / 12,671 ô; tổng sợi gần như không đổi (1.51 M).
- Q3 (nhân Strength hay lấy lớp gần nhất): số không phân xử (Strength chỉ có tác dụng khi artist chọn Take). Đề xuất
  nhân, như mặt nạ, chưa đo.

### Chưa kiểm

GUI (chỉ hython, đường controller headless); bản thử chỉ có luật mặc định (Share, Spread 0, không mặt nạ); sợi của bake
mới đo trên Goat (Helen chỉ so tập chủ); shot deform; Spread > 0 cục bộ.

### Q1 chốt lại (anh, qua lead 077): chỉ oval + Spread, mesh không cho lãnh thổ

Anh: mesh thường do artist kéo nhanh, không căn hết được, nên lãnh thổ mặc định của MỌI lock (mesh và vẽ) = oval gốc +
Spread (mặc định 0); chồng: Share; cảnh cũ vẫn bake owners (Spread không giới hạn). Bảng trên (theo shape) không còn
là mặc định. Đo lại, HEAD c8166c0 (luật = `logic.territory_*` của 7e381ff), hython, rest, Region subdivisions 2, mọi
lock cùng Spread, Share; "hôm nay" như trên. Sợi / lock: tỉ lệ mới chia hôm nay.

| Spread | Goat trọc cm² | Goat sợi | Goat trung vị | Goat lock ±25 % | Helen ed. trọc cm² | Helen ed. sợi | Helen ed. trung vị | Helen ed. lock ±25 % | Helen v01 trọc cm² | Helen v01 sợi |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| hôm nay | 4,568 | 399,302 | 1 | 76 / 76 | 0 | 99,925 | 1 | 62 / 62 | 0 | 99,927 |
| 0 | 5,689 | 226,839 | 0.33 | 9 | 561 | 15,841 | 0.30 | 23 | 561 | 15,746 |
| 1 cm | 5,279 | 322,299 | 0.63 | 20 | 462 | 30,677 | 0.57 | 7 | 466 | 30,098 |
| 2 cm | 4,784 | 436,954 | 0.85 | 25 | 339 | 49,106 | 0.99 | 7 | 349 | 47,544 |
| 2.5 cm | 4,553 | 491,774 | 0.96 | 24 | 289 | 56,606 | 1.11 | 8 | 303 | 54,422 |
| 3 cm | 4,322 | 545,373 | 1.05 | 25 | 243 | 63,463 | 1.21 | 9 | 263 | 60,452 |
| 4 cm | 3,878 | 649,177 | 1.13 | 26 | 153 | 76,912 | 1.49 | 6 | 183 | 72,437 |
| 6 cm | 3,101 | 828,704 | 1.47 | 19 | 27 | 95,942 | 1.61 | 5 | 49 | 92,605 |

(skin các group có lock: Goat 6,348 cm², Helen 636.4 cm². Sợi Helen không cố định như ở bảng shape: mật độ theo diện
tích có chủ.)

- **Goat**: Spread 2.5 cm cho trọc như hôm nay (4,553 / 4,568 cm²), trung vị sợi / lock 0.96, nhưng chỉ 24 / 76 lock
  trong ±25 %: hôm nay mỗi lock Goat mọc theo luật Compete quanh oval, mới thì Share đều quanh oval; chồng 868 cm²
  (hôm nay 213).
- **Helen: Spread phải ~6 cm** mới gần hết trọc (27 cm² helen_edited, 49 cm² v01; hôm nay 0), và lúc đó 96 % ô có 2+
  lock (Share chồng gần khắp đầu), chỉ 5 / 62 lock trong ±25 % sợi, trung vị 1.61. Oval Helen nhỏ so với skin: Spread 0
  để trọc 87 % ô. Không Spread nào giữ được phân bố Helen hôm nay (tốt nhất 23 / 62 ở Spread 0, khi đó tổng sợi còn
  16 %). Cảnh Helen cũ vẫn đúng nhờ bake; chỗ khác là cảnh mới dựng kiểu Helen (mesh phủ cả đầu) sẽ trọc tới khi artist
  tăng Spread / vẽ lớp Territory.
- Hình: `pics/goat_oval_vs_today.png` (hôm nay, Spread 0, 2.5 cm), `pics/helen_edited_oval_vs_today.png` (hôm nay, 0,
  2.5, 6 cm): xám trọc, màu một lock, trắng 2+ lock.
- Theo điều kiện của lead (Spread cần > 3 cm thì báo trước): Helen cần ~6 cm, đã báo lead kèm hình.
- **Anh chốt (qua lead 077, 2026-12-08): giữ Spread mặc định 0** cho cảnh mới (`config.TERRITORY_SPREAD_CM`,
  một chỗ duy nhất). Cảnh cũ giữ split nhờ bake; cảnh mới kiểu Helen thì artist tăng Spread / vẽ lớp Territory.

Độ trễ (bản thử update cục bộ của luật chỉ oval, Spread 0, cùng đường panel headless, trung vị 5 lần; HEAD 7e381ff):

| thao tác | Goat hôm nay | Goat chỉ oval | Helen edited hôm nay | Helen edited chỉ oval |
|---|---:|---:|---:|---:|
| Width | 0.97 s | 0.30 s | 0.28 s | 0.13 s |
| kéo handle giữa (lock mesh) | 1.24 s | 0.29 s | 0.40 s | 0.18 s |
| kéo handle (lock vẽ) | 1.15 s | 0.38 s | 0.35 s | 0.23 s |
| vẽ lock mới (rồi undo) | 2.00 s | 0.31 s | 0.41 s | 0.16 s |
| lần sửa vùng đầu sau khi mở | 8.19 s | 0.75 s | 2.47 s | 0.38 s |

0 ô lệch so với luật đầy đủ sau mọi lần sửa. Không còn `region_mesh` (mesh không cho lãnh thổ): phần vùng còn ~0.06 s
(Goat: đọc input 0.02, gốc / oval 0.003, luật 0.007 trên 6-26 ô, ghi 0.02); phần còn lại là cook Groom. Chỗ vẫn toàn
skin: thông tin skin (centroid, group: 0.006 s) và đọc danh sách lock phủ mỗi ô (0.002 s). Chưa đo: Spread > 0 cục bộ
(Dijkstra từ oval của lock đổi, trên vùng của nó), Take, mặt nạ, GUI thật.
