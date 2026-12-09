# MONO Grooming: Territory (thay Influence / Overlap / Max reach)

Thiết kế anh chọn: D = B + C (review `docs/plans/grooming_influence_review.md` mục 5, mockup
`sandbox/.../t152_new_drawn/mockups/territory.html` cột D; anh: "tôi cần tốt nhất", 2026-12-08). Lead 077 giao build
ngay trên nhánh của 098 (sau 5781f6f), không chờ release. Không push / PR khi chưa hỏi.

## Việc

| Việc | Nội dung | Xong khi | Trạng thái |
|---|---|---|---|
| W0 Spike luật | Luật Territory thuần numpy trong `logic` (mục "Luật"), nướng split cũ thành mặt nạ, đo trên Goat / Helen | số sợi từng lock, % gốc ngoài oval, thời gian; quyết câu hỏi Q1-Q3 | ✅ 100 · 0399e10 |
| W1 Model + logic | Setting `spread_cm`, `territory_mode`; lớp `territory` (Strength); schema mới + đọc cảnh cũ; `region_owners` / local update theo luật mới; pytest | pytest pass; luật cũ chỉ còn ở đường đọc cảnh cũ | ✅ 100 · 5346c8a |
| W2 Adapter + network | `_split_parts` đọc mặt nạ Territory; local update; thuộc tính cho Color by Territory; Paint theo lựa chọn (`grooming_masks`); accept bước mới | accept `--only` bước mới pass; Goat / Helen mở ra giống look (số sợi trước / sau) | ✅ 101 · 4b4c586 |
| W3 Panel | Hàng setting Spread / Take-Share; lớp Territory dưới hàng lock / group; view Color by Territory; nút Paint theo lựa chọn; bỏ Influence, menu Overlap, Max reach Advanced | grab offscreen 400 / 760 / 1100, contrast, checklist dcc-panel-design | ✅ 102 · 5ce6601 |
| W4 Kiểm | GUI trên màn phụ (vẽ lock, sơn vùng lock, sơn vùng group), flipbook, grooming-check, accept các bước bị đụng | báo số + hình cho anh | ✅ GUI xong (bfaecac); sửa whorl / rò Exclusive (d7dc84c), Root pull và lock dưới Exclusive (mục "Sau W4: Root pull và lock dưới Exclusive") |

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

**Luật đang chạy (anh chốt sau W4, qua lead 077, 2026-12-08; `logic.territory_owners`)**, thay mục 1, 4, 5 ở trên:

1. Lock mọc ở ô p khi với tới p và p trong oval gốc của nó (bất kể mặt nạ) hoặc e = Strength x m > 0.
2. **Take thắng Share**: ô có lock Take mọc thì chỉ lock Take có d / e nhỏ nhất giữ ô (d trong khung oval, <= 1 trong
   oval của nó), **kể cả trong oval gốc** của lock khác; lock Share không mọc ở đó. Ở Spread 0 (mặc định) Take chỉ có
   nghĩa ở chỗ hai oval chồng nhau, đúng cách anh làm (mặc định chồng hết, chỉ phân xử chỗ hình chồng).
3. **Share cộng, không chia**: mọi lock Share mọc ở p đều giữ đủ mật độ của mình, chỗ hai lock Share chồng dày bằng tổng
   hai lock (`owner_div` 1 cho mỗi chủ; network `region_cut` lấy `share_w` từ đó).
4. Cảnh cũ: chủ "nướng" (`territory_baked`, chưa bị cọ chạm) vẫn chia mật độ với nhau như cảnh cũ (theo e, đều khi bằng
   nhau); chủ không nướng trên cùng ô thì cộng. Ô chỉ có chủ nướng không ghi `owner_div`, network đọc như trước.
5. **Lock Spread 0 giữ mọi gốc trong oval gốc**: split ghi `territory_oval` + `territory_oval_frames` (oval luật dùng:
   gốc trên skin, a, b, nửa trục); `whorl_tag` đưa lên spine (`oval_only`, `oval_*`), `root_pick` dời mỗi gốc ngoài oval
   vào trong, trên skin của lock, chỗ xa các gốc đã có nhất (best-candidate, 12 lần thử): giữ số sợi, gốc vẫn đều. Gốc
   whorl không dời; gốc của lớp density (`hairgen_layers`) không dời.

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

## W2 kết quả (session 077 W2, nhánh `claude/territory-w2`, 2026-12-08)

Commit: dbe88f8, 6552bf6, 7de4849, 8b5d41e, 64cbfbe, 7934769, f9afddb, 4349c40. Code ở
`apps/houdini/grooming_territory.py` (adapter `split_regions` / `update_regions` gọi vào), `logic.territory_*`; ghi chú
trong `tools/fx/grooming/CLAUDE.md` mục "v0.4 Territory W2". Sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t155_territory_w2/`
(cảnh copy từ t152 trong `work/`, kết quả trong `out/`). Mọi số đo bằng hython, Houdini 22.0.466, frame rest.

API cho W3 (tên như handover của W3): `grooming_masks.mask_add(kind="territory", strength=)`, `mask_set(strength=)`,
`grooming_masks.territory_layer(node, scope, group, locks) -> (territory id, paint id)` (một undo step),
`config.COLOR_BY` có "territory" (mục 2 của menu Color by trên HDA) + `config.TERRITORY_VIEW = True`,
`adapter.set_display(node, mode, "territory")`. HDA build lại (`otls/mono_grooming.hdalc`).

### Bake cảnh cũ (check3, chạy đơn luồng `HOUDINI_MAXTHREADS=1`)

| cảnh | HEAD | lock | out0 / out1 sau bake | tập chủ khác | `differ` (luật sẽ cho khác) | bake | 4 sửa rồi 4 undo |
|---|---|---:|---|---:|---:|---:|---|
| goat_try | f9afddb | 79 | byte-equal / byte-equal | 0 | 0 | 3.1 s | byte-equal |
| helen_edited | 7934769 | 62 | byte-equal / byte-equal | 0 | 28 | 0.81 s | byte-equal |
| helen_v01 | f9afddb | 61 | byte-equal / byte-equal | 0 | 613 | 0.81 s | byte-equal |

- Split rule 3 (Goat, Helen edited) thành rule 4; Helen v01 (split trước `region_rule`) giữ rule cũ, sửa vùng không
  đổi gì (mode none) tới khi Update regions. Helen v01 đa luồng ra khác nhau giữa hai lần chạy (hairclump), đã biết.
- Sau bake, sửa cục bộ (Width, handle, Spread 1 cm, Take): số ô có tập chủ khác luật đầy đủ <= `differ` (Goat 0, Helen
  edited 28 rồi 0 khi Spread / Take tính lại cả group). Thứ tự chủ ở ô không tính lại giữ của split cũ (Helen edited
  4,966 ô), chỉ ảnh hưởng `lock_owner` (Color by Lock).

### Độ trễ (timing4, đa luồng, trung vị 5 lần sau 1 lần làm nóng, HEAD f9afddb)

Giây toàn bộ (phần vùng trong ngoặc). `w2` = cảnh cũ đã bake (mọi lock Spread không giới hạn, lớp Territory nướng),
`fresh` = cùng cảnh, Update regions theo luật mới, không bake. Lock thử: Goat hair_top_35, Helen hair_bang_11.
Spread / Take / Mask đo trên lock đó sau khi đã đặt Spread 1-2 cm (script đổi qua lại 1 / 2 cm).

| thao tác | Helen w2 | Helen fresh | Goat w2 | Goat fresh |
|---|---:|---:|---:|---:|
| Width | 0.29 (0.13) | 0.19 (0.05) | 0.76 (0.47) | 0.43 (0.17) |
| kéo handle giữa | 0.41 (0.14) | 0.22 (0.06) | 0.73 (0.43) | 0.46 (0.16) |
| kéo handle lock vẽ | 0.36 (0.13) | 0.23 (0.05) | 0.75 (0.44) | 0.47 (0.15) |
| vẽ lock mới | 0.33 (0.13) | 0.17 (0.05) | 0.74 (0.43) | 0.38 (0.14) |
| Spread 1 / 2 cm | 0.33 (0.13) | 0.21 (0.05) | 0.88 (0.47) | 0.43 (0.17) |
| Take bật / tắt | 0.30 (0.13) | 0.20 (0.06) | 0.84 (0.55) | 0.43 (0.16) |
| fill lớp Territory | 0.29 (0.13) | 0.15 (0.06) | 0.76 (0.45) | 0.35 (0.14) |
| lần sửa vùng đầu sau khi mở (1 lần) | 1.01 (0.46) | 0.53 (0.17) | 2.77 (1.72) | 1.03 (0.26) |

- Fill lớp Territory trước 7934769: Helen w2 1.38 s, Goat w2 5.3 s (mọi lock dưới lớp bị gọi tên).
- Cảnh bake chậm hơn fresh ~0.3 s ở Goat: đọc giá trị lớp nướng (`baked_layer_values`, masks 0.17 s) và luật trên
  danh sách reach dài (mỗi ô liệt kê mọi lock cùng group).
- Lần sửa đầu sau khi mở cảnh bake: Goat 1.72 s phần vùng (masks 1.16 s: đọc mask lần đầu, bảng nướng chưa có cache).

### Nét cọ trên lớp nướng (strokecheck, code của 4349c40, đo trước khi commit)

Một nét 1 cm, giá trị 1, cách gốc lock <= 4 cm ở chỗ lock chưa có skin, rồi một nét giá trị 0 cùng chỗ:

| cảnh | lock | nét: toàn bộ (vùng) | ô tính lại | ô đổi chủ | xa nhất | chỉ thêm lock đó | lệch luật trước / sau |
|---|---|---:|---:|---:|---:|---|---:|
| helen_edited_w2 | hair_bang_12 | 0.42 s (0.20) | 30 | 30 | 1.32 cm | có | 28 / 28 |
| goat_try_w2 | hair_top_12 | 1.24 s (0.46) | 19 | 14 | 1.17 cm | có | 0 / 0 |

Trước 4349c40 nét cọ tính lại cả reach của lock (cả group): Goat 5.0 s (vùng 4.1 s, 95,456 ô), Helen 1.2 s, và Helen
đổi 58 ô tới 16 cm (28 ô lệch luật của split cũ bị kéo về luật). Nét giá trị 0 sau đó: Helen 0.15 s, Goat 0.52 s;
cọ có falloff nên vài ô còn giá trị > 0 (29 / 13 ô khác lúc đầu, đều trong 1.32 cm).

### Trường hợp nặng (đo trong check3, lock nướng, Spread không giới hạn)

Lần đầu đổi Spread của lock nướng (không giới hạn -> 1 cm) hay bật Take: reach đổi trên cả group, tính lại toàn
skin: Goat Spread 3.7 s / Take 4.1 s (95,456 ô), Helen 1.3 s / 0.8 s (24,320 ô). Fill cả lớp nướng của lock (mọi giá trị
đổi) cũng tính lại cả group: chưa đo riêng, ước như Take.

### View và Paint theo lựa chọn (viewcheck, helen_edited_w2)

Menu Color by 3 mục; out0 / out1 giống nhau ở Lock và Territory; view: 24,382 prim skin + 62 vòng oval
(`hou.SimpleDrawable`); `territory_layer` một lock dùng lại lớp nướng, hai lock thêm 2 lớp trong 1 undo, undo sạch, lớp
group ổn định.

### Accept

`accept_v03.py --only territory` (helen_edited, helen_v01; mỗi cảnh một process đơn luồng): 9 / 9 pass ở 7934769
(`t155_territory_w2/accept/`), **11 / 11 pass** với bước nét cọ mới (`terr_*_stroke_local`, code của commit sau
4349c40, `t155_territory_w2/accept3/`): helen_edited nét trên lock hair_bang_12 (chưa bị sửa ở bước trước) đổi 30 ô,
xa nhất 1.32 cm, chỉ thêm lock đó, 30 ô tính lại (vùng 0.17 s); helen_v01 không đổi gì (split cũ, mode none); 5 undo
về đúng byte lúc bake.

### Chưa kiểm

- GUI thật: chưa mở Houdini GUI; drawable của view Territory, vẽ lock và sơn thật trong viewport chưa thấy bằng mắt.
- Sau khi mở lại cảnh lưu ở Color by Territory, drawable chỉ hiện lại ở lần ghi split hoặc set_display đầu tiên.
- Accept bước persist / check chưa chạy (chỉ `--only territory`); grooming-check chưa chạy.
- `logic.NEIGHBOUR_SETTINGS` (lock vẽ mới copy setting lock cạnh) chưa copy `spread_cm` / `territory_take`: lock vẽ
  cạnh lock nướng có Spread 0 (mặc định), không phải -1. Có nên copy không là quyết định của anh / lead. (t168: copy cả
  hai, trừ Root spread âm của bake: mục t168 cuối file.)
- Helen v01 (split trước rule 3) không cập nhật cục bộ tới khi Update regions.
- Shot deform, Goat sợi sau sửa (chỉ so tập chủ và hash output).

## W4 kết quả (session kiểm W4, nhánh `claude/territory-w4-check-63cd13` từ 7b53cac, 2026-12-08)

Houdini 22.0.466 GUI trên màn phụ (DELL U2720Q, `gui.lock`, prefs riêng, PID riêng), điều khiển qua fxhoudini MCP gọi
controller của panel docked (không chuột / phím thật), đa luồng. Sandbox `E:/01 Dev/sandbox/claude/grooming/tests/t154_territory_w4/`
(cảnh copy từ t155 trong `work/`, module kiểm `py/w4.py` / `py/w4g.py`, số trong `out/`, hình flipbook + grab panel trong
`pics/`). Hai lỗi tìm thấy, đã sửa có test: d96256a, 5fc46c6 (dưới).

### Cảnh cũ mở ra (bake, GUI đa luồng)

| cảnh | sợi trước / sau | out0 / out1 | tập chủ khác | lock đổi số sợi | bake |
|---|---:|---|---:|---:|---:|
| goat_try | 399,302 / 399,302 | byte-equal / byte-equal | 0 | 0 / 76 | 3.0 s (79 lớp) |
| helen_edited | 99,929 / 99,929 | byte-equal / byte-equal | 0 | 0 / 62 | 0.85 s (`differ` 28) |
| helen_v01 | 95,464 / 95,464 | byte-equal / byte-equal | 0 | 0 / 61 | 0.53 s (rule cũ, `differ` 613) |

Sửa đầu tiên sau khi mở (Width 1.1 qua panel, gồm bake): Helen 2.1 s (vùng 0.82), chỉ hair_bang_11 đổi sợi (177 -> 180);
Goat 5.0 s (vùng 2.96), không lock nào đổi sợi. Dòng trạng thái không có câu "Influence converted to Territory layers
(N locks)" mục "Đọc cảnh cũ" nói: panel chỉ nói việc vừa làm ("Lock width × = 1.1 on hair_bang_11").

### Độ trễ (GUI, trung vị 5 lần: lệnh panel + cook output 0; viewport chưa vẽ trong lúc đo)

| thao tác | Helen GUI | Helen W2 headless | Goat GUI | Goat W2 headless |
|---|---:|---:|---:|---:|
| Width (lock mesh) | 0.29 (vùng 0.13) | 0.29 | 0.78 (0.40) | 0.76 |
| kéo handle giữa (lock mesh) | 0.27 (0.11) | 0.41 | 0.72 (0.42) | 0.73 |
| kéo handle lock vẽ | 0.27 (0.13) | 0.36 | 0.79 (0.43) | 0.75 |
| vẽ lock mới | 0.57 (0.10) | 0.33 | 0.90 (0.33) | 0.74 |
| nét cọ lớp nướng của lock | 0.48 / 0.41 | 0.42 | 0.91 / 0.67 | 1.24 |
| nét cọ lớp group mới (sau fix) | 1.14 (24,320 ô) | | 3.8-3.9 (95,456 ô) | |
| Take lần đầu trên lock nướng | 0.98 | | 3.9 | 4.1 |

Vẽ lock mới chậm hơn headless ~0.2 s ở cả hai (hook ghi của Draw lock + refresh panel). Lock mesh đo: Helen hair_bang_11,
Goat hair_top_35; lock vẽ: Helen drawn_01, Goat forehead_03.

### Lock vẽ mới (Spread 0 mặc định)

| cảnh | lock | oval (nửa trục) | ô có | tâm ô xa nhất (d oval) | sợi | gốc ngoài oval | xa nhất ngoài viền |
|---|---|---|---:|---:|---:|---:|---:|
| Helen | hair_base_22 | 1.0 x 0.3 cm | 5 | 0.95 | 66 | 18 (d max 1.50) | 0.34 cm |
| Goat | main_01 | 1.0 x 0.3 cm | 3 | 0.64 | 160 | 27 (d max 1.59) | |

Luật đúng (mọi ô của lock có tâm trong oval), nhưng gốc rải trên cả ô: ô skin chỗ đó ~0.2 cm² (~0.45 cm cạnh) so với
oval sâu 0.6 cm, nên 27-17 % gốc nằm ngoài viền oval tới ~0.34 cm. Muốn "gốc nằm trong oval" đúng nghĩa thì cần cắt gốc
theo oval khi rải hoặc ô mịn hơn: quyết định của anh / lead, chưa sửa. **Đã sửa sau W4** (anh chốt: giữ số sợi, dời gốc
vào oval): xem "Sau W4: hai quyết định của anh".

### Sơn Territory, Take / Share, Strength

- Lock (Paint territory trên lock nướng, dùng lại lớp "Baked split"): nét trắng 1 cm cho Helen hair_base_05 thêm 11 ô
  (3,822 -> 3,885 sợi, hair_base_02 nhường 63), xa nhất 1.17 cm; Goat hair_top_12 thêm 10 ô (20,235 -> 20,569). Nét đen
  0.8 cm trong ô của lock, ngoài oval: Helen 1 ô bỏ lock (thành trọc: lock khác nướng có mặt nạ 0 ở đó), Goat 0 ô. Mặt nạ
  nhạt dần ở rìa cọ còn > 0 nên lock vẫn mọc (Share chỉ chia mật độ theo e, một mình thì không giảm): nét đen mềm gần như
  không đổi gì cho tới khi đen hẳn.
- Group (Paint theo lựa chọn trên group): **lỗi 1** — "This MONO Grooming adapter has no territory_layer: update the
  suite": panel W3 gọi `adapter.territory_layer`, W2 để hàm trong `grooming_masks` không export qua adapter (test panel
  stub adapter). Lock trên chạy được chỉ vì lớp đã có. Sửa d96256a (+ test mọi tên `_call(...)` của panel có trong adapter).
- **Lỗi 2** — nét đen trên lớp group mới của hair_back (Helen): 9 ô dưới nét vẫn giữ hair_back_11 dù mặt nạ = 0 (10 ô lệch
  luật đầy đủ quanh nét). Nguyên nhân: `parts()` ghi chữ ký lớp của lock bằng `groups_of` của luật, = "" khi skin không có
  thuộc tính `group` (Helen, Goat), còn mặt nạ áp lớp group theo group của lock trong data; nét bị coi là "nét chỉ trên lớp
  nướng" (`mask_only`) và chỉ tính lại ô nướng bị chạm. Sửa 5fc46c6 (`lock_signatures`, test). Sau fix: 0 ô lệch luật; Goat 0.
- Giá của fix: lớp group / All / nhiều lock không nướng không đi `mask_only`, mỗi nét tính lại cả reach của lock dưới
  lớp, ở cảnh nướng (Spread không giới hạn, skin không group) là cả skin: Helen 1.14 s, Goat 3.8-3.9 s mỗi nét; và kéo các
  ô split cũ không theo luật về luật (Helen 28 ô, xa tới 15 cm). Muốn nhanh: lưu giá trị lớp không nướng lúc split để biết
  ô nào nét chạm (như `touched` của lớp nướng). Chưa làm: việc riêng, báo lead.
- Take: Take trên một lock khi hàng xóm Share không đổi ô nào (Helen hair_base_22, Goat hair_tail_01: 0 ô): theo code
  (`territory_owners` bước 3), lock Share luôn được giữ, Take chỉ giành với lock Take khác. Tooltip panel nói "Take: the
  lock takes the skin from the others". Đặt Take thêm cho hàng xóm: Helen hair_base_14 -> 10 ô đổi, hair_base_22 66 -> 107
  sợi; Goat hair_tail_03 -> 68 ô đổi (1,494 -> 1,587, hair_tail_01 1,141 -> 1,079). Luật hay tooltip đúng: anh / lead chốt.
  **Đã đổi sau W4** (anh chốt: Take thắng Share, cả trong oval; Share cộng): xem "Sau W4: hai quyết định của anh".
- Strength lớp của hair_base_22 (Take, trong oval chung với lock Share): 0.3 / 1 / 3 -> 83 / 107 / 130 sợi, hàng xóm
  giảm tương ứng; mỗi lần 0.36-0.38 s (5 ô).
- Color by Territory: menu và drawable chạy (xám đậm trọc, màu lock, trắng chung, oval theo màu lock). Trắng dưới shading
  ra xám nhạt, vẫn phân biệt được với xám trọc 0.32.

### grooming-check và accept

- `qc_metrics` (helen_edited, ref v006): FAIL 1 check, `root_spacing_low` 0.40 (ref 0.51, giới hạn 0.45); mọi check khác ok.
  Cùng cảnh với suite trước Territory (0.1.52, `t152_new_drawn/base_suite`): bảng check trùng từng dòng, nên lỗi có sẵn từ
  trước trên cảnh này, không do Territory (outputs byte-equal). `qc/helen_edited*/qc_report.md`. `qc_capture` (hình GUI)
  không chạy: hình của W4 là flipbook ở `pics/`.
- `accept_v03 --only territory` thêm bước `terr_*_group_stroke` (nét đen 1 cm trên lớp group mới của lock c: c mất ô ở
  đó, 0 ô lệch luật trong 3 cm). **12 / 12 pass** (+1 not_here), `t154_territory_w4/accept2/`:
  helen_edited: bake byte-equal, 4 sửa đúng luật (<= 28), nét lớp nướng 30 ô trong 1.32 cm, nét lớp group hair_bang mới: c mất
  1 ô, 0 ô lệch luật (tính lại 24,320 ô, vùng 1.56 s), 7 undo về đúng byte; helen_v01: split cũ, không đổi gì. Lần chạy
  trước (`accept/`) fail 2 check `local_is_the_rule` chỉ vì bộ đếm bước chưa loại bước mới; đã sửa. Chưa chạy bước mới
  trên code trước fix 5fc46c6 (pytest của fix có kiểm phần thuần).

### Chưa kiểm

- Mở lại cảnh lưu ở Color by Territory: drawable cũ cùng đường dẫn node còn trong `_VIEW` từ lần mở trước, nên "hiện lại"
  không kết luận được; cũng thấy drawable của cảnh trước có thể còn sau khi mở cảnh khác cùng đường dẫn node.
- Nét cọ thật trong viewport (chuột): chỉ lệnh adapter của một nét (`mask_stroke`) + controller; Draw lock state thật.
- Hình cận lock: `frameBoundingBox` trong flipbook không canh giữa lock (hình cận lệch khung); hình toàn đầu dùng được.
- Shot deform; Helen v01 sau Update regions; Goat group stroke sau fix chỉ đo thời gian và 0 ô lệch luật.

### Sau W4: hai quyết định của anh (qua lead 077, 2026-12-08)

Luật mới ghi ở mục "Luật đang chạy" (phần Luật). Code: `logic.territory_owners` (Take thắng Share cả trong oval, Share
cộng, `owner_div`), `grooming_territory` (`territory_oval` / `territory_oval_frames`, `_set_divs`), `build_hda`
(`region_prims` / `region_cut` đọc `owner_div`, `whorl_tag` + `root_pick` dời gốc vào oval), cache key (`oval_*`,
`CACHE_NET_VERSION` ...-oval-1). Tooltip Take viết lại. Sandbox `t154_territory_w4/fu/` (`fu.py`, `out/*.json`, `pics/`).

**1. Gốc trong oval (lock Spread 0, giữ số sợi).** hython, cảnh đã bake, vẽ lock mới A (rank 60), so dời gốc tắt / bật:

| cảnh | lock | sợi tắt / bật | gốc ngoài oval tắt | bật | d max tắt / bật |
|---|---|---:|---:|---:|---:|
| Helen edited | hair_base_22 | 152 / 152 | 55 (36 %) | 0 | 1.84 / 0.989 |
| Goat | hair_tail_07 | 141 / 141 | 38 (27 %) | 0 | 1.80 / 0.995 |

Helen 152 sợi (W4: 66) vì Share giờ cộng: 5 ô của lock đều chung với lock nướng. Goat ra hair_tail_07 (W4 là main_01):
`draw_lock` đặt group theo skin nhiều nhất, cùng nét. Gốc dời về đúng oval của luật (`logic.root_oval`); oval riêng
của network (`fp_*`) lệch ~3 mm và ~10 độ, dời theo nó còn 41 gốc ngoài. Hình: `fu/pics/helen_roots_in_oval.png`,
`goat_roots_in_oval.png` (khung oval, cm; đỏ ngoài, xanh trong).

**2. Share cộng, Take thắng Share.** Vẽ thêm lock B = nét của A dời dọc trục a của oval A:

- Helen, dời 0.8 cm: chồng 1 ô (0.21 cm²), `owner_div` [1, 1, 2, 2] (A, B cộng; 2 lock nướng chia nhau như cũ). Share:
  A giữ 152 sợi (17 gốc trên ô chung), B 96 (38). B Take: B một mình giữ ô, A 120 sợi, 0 gốc trên ô; B 96.
- Goat, cùng nét (dời 0): hai oval trùng hẳn, 6 ô chung, `owner_div` [1, 1]. Share: A 141, B 141 (chỗ chung dày gấp đôi).
  B Take: B giữ cả 6 ô, **A còn 0 sợi** (mọi skin của A nằm trong oval B). Dời 0.2 / 0.5 / 0.8 cm: 0 ô chung (gốc sau khi
  bám skin cách nhau 0.62 cm ở 0.2; ô Goat ~0.4 cm, các ô của A và B xen nhau, không tâm ô nào trong cả hai oval).
- Mọi lock trong các lần chạy: 0 gốc ngoài oval.

**Cảnh cũ vẫn byte-equal.** Bake không ghi lại chủ (`territory_baked` giữ split cũ); chủ nướng chia nhau như cũ (`divide`
từ `baked_layer_values`), split cũ không có `owner_div` nên network đọc `owner_w` / số chủ như trước; lock nướng có Spread
-1 nên không lock nào vào `territory_oval`, root_pick không dời gốc. Đo đơn luồng (`HOUDINI_MAXTHREADS=1`, `fu/bake.py`):
Goat, Helen edited, Helen v01: output 0 / 1 byte-equal, 0 ô đổi tập chủ, không lock đổi số sợi.

**Kiểm.** pytest 2156 pass / 14 skip. `accept_v03 --only territory`: 12 / 12 pass + 1 not_here (`t154_territory_w4/accept3/`).

**Chưa làm / chưa kiểm.**
- Gốc whorl và gốc lớp density (`hairgen_layers`) không dời vào oval; `thin_order` xếp gốc start theo chỗ trước khi dời.
- Take có thể làm lock Share trọc hẳn (Goat ở trên); Take có Spread > 0 cũng lấy hết ô của lock Share trong reach.
- Điểm 3 (sơn Territory ở Spread 0, tốc độ nét group): anh đang quyết, không đổi.
- GUI (nét chuột thật, nhìn viewport): chưa chạy cho hai đổi này; hình là plot từ số gốc, không phải flipbook.

### Sau W4: bỏ lớp Territory, tên hiển thị mới (anh, qua lead 077, 2026-12-08)

**Bỏ lớp Territory.** Panel không còn hàng lớp Territory, Strength, Paint territory (menu lock / group, New layer).
Cắt vùng thì dùng density paint; chỗ gốc mọc đến từ oval gốc và Root spread. Adapter từ chối mọi sửa trên lớp đông của
bake (`grooming_masks._not_frozen`: thêm dưới, xoá, dời, đặt, cọ). Bỏ cùng: `territory_layer`, `pick_layer`,
`paint_layer_for`, `lock_signatures` / `mask_changes` / bản ghi `territory_masks`, `territory_update(mask_only=)`,
`_influence_update`, `territory_props`, mục TERRITORY của panel, và các test / bước accept của chúng
(`terr_*_stroke_local`, `terr_*_group_stroke`).

**Cảnh cũ.** Bake (schema 10) giữ nguyên: mỗi lock một lớp Territory ẩn + một lớp paint (da đông), split đọc
`territory_baked` khi digest còn khớp; panel không hiện gì của nó. Lớp Influence cũ mà schema 10 đổi thành Territory
(tắt) vẫn nằm trong data, không hiện. Sửa một lock nướng: reach là cả group, nó mọc ở chỗ reach tới và (trong oval
hoặc da đông > 0), nên đổi shape vẫn giữ da cũ, thêm vùng gốc mới; đặt Root spread thì da cũ bị cắt còn tới chừng đó
ngoài vùng gốc (0: chỉ vùng gốc); Reset Root spread về 0 (kế thừa).

**Tên hiển thị** (tên nội bộ giữ, cảnh cũ mở được):

| nội bộ | hiển thị | chỗ |
|---|---|---|
| `territory_take` | Exclusive (Off / On, mặc định Off) | SETTINGS của lock / group / All locks |
| `spread_cm` | Root spread (cm), mặc định 0 | Advanced (gập, cuối Properties) |
| Color by "territory" | Root area | Color by mục 2 (HDA + panel) |

Không còn chữ Territory / Take / Share hiển thị (test `test_grooming_territory_panel.py` quét Properties và nhãn
panel). Tooltip Density sửa: chồng nhau thì cộng, trừ khi một lock Exclusive. Advanced dời xuống cuối (sau Effects on
this lock): đặt sau SETTINGS thì dòng Section trông như nằm trong Advanced.

**Kiểm.**
- pytest 2149 pass / 12 skip.
- Bake đơn luồng (`t154_territory_w4/fu2/`, `HOUDINI_MAXTHREADS=1`): Goat (79 lock, 92 s), Helen edited (62, 46 s),
  Helen v01 (61, 59 s): output 0 / 1 byte-equal, 0 ô đổi tập chủ, không lock đổi số sợi.
- Accept `--only territory` (`t154_territory_w4/accept4/`, 93 s): **14 / 14 pass** + 1 not_here. Helen edited, lock c
  = hair_bang_12 (nướng): cọ lên da đông bị từ chối, 0 byte đổi; Width 1.15 giữ 13 / 13 ô (mất 0, 7 điểm tính lại,
  0.17 s); Root spread 0 còn 7 ô, 0 ô ngoài vùng gốc, 0 ô lệch luật (0.81 s); 6 undo về đúng byte lúc bake. Helen v01
  (split cũ, mode none): không đổi gì. Bước bake / local / undo như accept3.
- Grab offscreen 400 / 760 / 1100 x 1 / 1.5 (`t154_territory_w4/grabs/out/`, `w4_lock_*`, `w4_baked_*`, `w4_all_*`,
  thêm `*_tall_w760_s1` cho thấy Advanced): 0 tràn; ô nhỏ chỉ là nút xoá của ô Filter và nút tràn menubar của Qt (có
  từ trước).

**Chưa kiểm.** GUI thật (chuột, viewport) cho bản bỏ lớp; HDA build lại chỉ đổi nhãn Color by, chưa mở trong GUI.

### Sau W4: gốc rải thẳng trên oval (anh duyệt, qua lead 077, 2026-12-08)

**Nguyên nhân lỗ trong oval.** Gốc rải theo từng ô skin của lock; lock chỉ có ô có tâm trong oval; ô ~0.45 cm so với
oval sâu 0.6 cm. Ô vắt qua viền mà tâm ngoài thì không có gốc nào, nên một phần oval trọc (Helen hair_base_22, bên
trái); root_pick chỉ kéo gốc ngoài vào trong nên gốc dồn sát viền.

**Đổi.** Lock Spread 0, không nướng: `region_frame` rải lưới mẫu trên oval (trên skin, đúng oval của luật), giữ mẫu ở
chỗ lock được mọc (ô của nó, hoặc ô viền có tâm ngoài oval, cùng group, không lock Exclusive nào giữ); số sợi = density
x diện tích skin của các mẫu đó, không còn sợi start thêm. `root_pick` đặt mọi gốc riêng lên các mẫu: best-candidate
rồi 12 bước Lloyd, chỗ cuối là tâm có trọng số của các mẫu của nó, đặt lại lên skin. Seed theo lock id. Khoá cache
thêm `oval_ctx` (chủ và cờ Exclusive của các điểm quanh oval) để lock bị hàng xóm lấy viền thì nấu lại. Lock nướng và
Spread > 0 giữ đường cũ. Code: `build_hda` (region_frame, region_start, root_pick, whorl_tag), `grooming_territory`
(`territory_take_locks`), adapter (`oval_ctx`, `CACHE_NET_VERSION` ...-oval-2). Sandbox `t154_territory_w4/fu3/`.

**Số** (lock vẽ mới A, như `fu/pics`; cm, khung oval; "viền" = gốc có rho > 0.95, "đều" = N x (1 - 0.95²)):

| | gốc | density x area | vòng trống lớn nhất | NN min / median | viền / đều | ngoài oval |
|---|---:|---:|---:|---:|---:|---:|
| Helen hair_base_22 trước | 152 | 141.4 | 0.223 | 0.035 / 0.055 | 13 / 14.8 | 0 |
| Helen hair_base_22 sau | 143 | 141.4 | 0.126 | 0.053 / 0.073 | 5 / 13.9 | 0 |
| Goat hair_tail_07 trước | 141 | 141.4 | 0.216 | 0.031 / 0.060 | 12 / 13.7 | 0 |
| Goat hair_tail_07 sau | 142 | 141.4 | 0.069 | 0.061 / 0.077 | 3 / 13.8 | 0 |

- Khoảng đều sqrt(area / N) ~0.081 cm. Vòng trống 0.126 cm của Helen ở mũi hẹp bên phải oval (x 0.96, y -0.08).
- Viền ít hơn "đều": dải rho > 0.95 chỉ dày 0.015-0.05 cm, mỏng hơn nửa khoảng cách gốc; gốc đều (Lloyd) đứng cách
  viền ~nửa khoảng, không dồn lên viền. "Đều" ở đây là rải ngẫu nhiên đều, không phải chuẩn cho Lloyd.
- Số sợi: 143 / 142 so với 141.4 (diện tích phẳng); diện tích trên skin lớn hơn chút vì skin nghiêng so với oval.
- Chồng nhau (lock B vẽ dời 0.8 cm ở Helen, trùng nét ở Goat): Share: Helen A 143, B 143 (A 11, B 31 gốc trên ô chung);
  Goat A 142, B 142. B Exclusive: Helen A 116, 0 gốc trên ô chung; Goat A 0 (mọi skin của A trong oval B), B 142.
  Mọi lần: 0 gốc ngoài oval.
- Gốc whorl: không dời, vẫn ở whorl. Gốc lớp density (`hairgen_layers`): rải theo ô của region (tâm trong oval), nên
  có thể lố viền tới nửa ô; đọc từ code, chưa đo.
- Hình: `t154_territory_w4/fu3/pics/helen_roots_before_after.png`, `goat_roots_before_after.png`.

**Kiểm.** pytest 2149 pass / 12 skip. Bake đơn luồng (`fu4/`): Goat, Helen edited, Helen v01 byte-equal, 0 ô đổi chủ,
không lock đổi số sợi. `accept_v03 --only territory` (`accept5/`, 103 s): 14 / 14 pass + 1 not_here.

**Chưa kiểm.** GUI thật; nhìn tóc trong viewport (hình là plot từ toạ độ gốc); lock whorl Spread 0; lock có lớp density.

### W4 GUI thật trên bản cuối (bfaecac, 2026-12-08)

Houdini GUI trên màn phụ (gui.lock, prefs riêng `houdini22.0`, fxhoudini MCP), panel dock thật, mọi thao tác qua
controller / widget của panel. Hình: flipbook viewport và grab offscreen của panel, không chụp màn hình. Sandbox
`t154_territory_w4/gui5/` (`out/gui_*.json`, `pics/`), helper `py/w5g.py`.

| | Helen edited | Goat |
|---|---|---|
| Chữ cũ (Territory / Take / Share / Strength) trên nhãn, nút, tooltip, menu, dòng cây | 0 | 0 |
| Exclusive (Off / On, mặc định Off), Root spread trong Advanced, Color by root area | có, chạy | có, chạy |
| Sửa đầu tiên sau khi mở (Width 1.1, gồm bake) | hair_bang_11 177 -> 180 sợi, lock khác không đổi, 2.0 s | hair_top_10, 0 lock đổi số sợi, 399302 sợi giữ nguyên, 5.2 s |
| Lock nướng: Width | hair_bang_12 13 -> 13 ô, mất 0 | hair_top_12 193 -> 213 ô, mất 0 (giữ skin cũ + vùng gốc) |
| Lock nướng: Root spread 0 | 13 -> 7 ô, 0 ô ngoài oval | 213 -> 173 ô, 0 ô ngoài oval, 0 gốc ngoài oval |
| Lock vẽ mới A: gốc / density x area / ngoài oval | 143 / 141.4 / 0 | 142 / 141.4 / 0 |
| A: vòng trống lớn nhất / NN min (cm) | 0.126 / 0.053 | 0.068 / 0.061 |
| Share (B dời 0.8 cm / trùng nét) | A 143, B 143 | A 142, B 142 |
| B Exclusive | A 116, B 143, 0 ô chung | A 0, B 142 |
| Width, median 5 (s) | 0.269 | 0.856 |
| Handle lock mesh / lock vẽ, median 5 (s) | 0.281 / 0.263 | 0.841 / 0.728 |
| Vẽ lock mới / xoá, median 5 (s) | 0.554 / 0.214 | 0.933 / 0.597 |

Số gốc, vòng trống và Share / Exclusive trùng với lần chạy headless (`fu3/`). Exclusive On / Off và Root spread 0.5
qua widget: lưu đúng, cập nhật region "local" chỉ lock đó (0.11 s). Cảnh cũ mở không đổi: bake byte-equal ở `fu2/`,
`fu4/` (headless); trong GUI lần sửa đầu chỉ đổi lock được sửa.

Hình: `gui5/pics/helen_edited_AB_roots.png`, `goat_try_AB_roots.png` (gốc trong khung oval),
`*_colorby_rootarea_AB.png` (flipbook Color by root area), `*_panel_*.png` (panel), `helen_edited_0{1,2}_*.png`
(lock nướng trước / sau Root spread 0).

**Thấy thêm, ngoài W4, chưa sửa.** helen_edited có anim nối (`anim_wired` 1) mà Shot deform tắt: output 1 vẫn để
các lock mesh ở chỗ shot (x 78, y 30, z 331, từ input 2 `OUT_HAIR_ANIM`), lock vẽ và scalp ở rest. Có từ trước
thay đổi này; nên đo gốc lock nướng mesh của Helen trong khung oval không được (đếm ô thì được, ở trên).

**Chưa kiểm.** Nhìn tóc mọc trong viewport ở cận cảnh (flipbook chụp xa, plot là từ toạ độ gốc); lock whorl
Spread 0; lock có lớp density; Helen v01 trong GUI (chỉ headless).

### Sau W4: gốc whorl và rò Exclusive (lead 077, 2026-12-08; sandbox `t154_territory_w4/fx1/`)

**Lỗi thấy.** Helen edited bỏ nướng (mọi lock Spread 0, như hình 5a / 5b): hair_bang_08 có 15 cặp gốc trùng chỗ và
32 cặp gần hơn 0.02 cm; hair_bang_07 4 và 20. Lead đoán oval thò ra ngoài mép scalp. Đo thì không phải: gốc của hai lock
cách mép scalp ~7 cm.

**Nguyên nhân.** Hai lock là lock whorl: ngoài 85 gốc riêng (150 x 0.5675 cm², đúng density x diện tích) có 57 gốc
whorl (`whorl_n`, whorl_fill x mặt cắt đầu lock). `root_pick` chỉ trải gốc riêng lên oval (85 gốc: 0 cặp gần, 0 gốc ngoài
oval). Gốc whorl vẫn đặt theo đĩa hướng dương 0.7 cm quanh tâm whorl (nằm ngoài oval, khoảng cách oval 1.57) rồi
`root_place` chiếu lên region của lock (3 ô), nên dồn lên mép region: 27 / 57 gốc ngoài oval (tới 2.0), 24 cặp < 0.02 cm,
15 cặp trùng. Cả cảnh: 2,097 cặp < 0.02 cm trên 62 lock, tất cả từ gốc whorl. Mẫu trên oval không lỗi: 3,383 mẫu,
không mẫu trùng, cách nhau 0.012-0.013 cm.

**Sửa** (`build_hda` root_pick, root_place, region_frame; `CACHE_NET_VERSION` ...-oval-3):
- Lock Spread 0 có whorl: giữ số gốc whorl theo phần đĩa whorl nằm trên oval (mật độ đĩa x diện tích skin của oval trong
  đĩa), bỏ phần còn lại; gốc giữ lại trải đều cùng gốc riêng (Lloyd), vẫn là gốc bắt đầu lock (nối ở u 0);
  `root_place` không đặt lại theo đĩa.
- Rò Exclusive: lock Share bỏ mẫu nằm trong oval của lock Exclusive (Spread 0, khung oval của split đông), cả trên ô
  luật cho nó theo tâm. Trước: hair_bang_07 còn 9 gốc trong oval hair_bang_08 Exclusive (ô ~0.16 cm, oval sâu 0.24 cm).
- Không đổi luật phủ (Root spread 0 mặc định). Lock nướng, Spread > 0 giữ đường cũ.

**Số** (Helen edited bỏ nướng, headless, `fx1/out/before_*`, `after_*`, `after2_excl`):

| | trước | sau |
|---|---:|---:|
| Cặp gốc < 0.02 cm, cả 62 lock (Share) | 2,097 | 0 |
| hair_bang_08: sợi / cặp < 0.02 / trùng / ngoài oval | 142 / 32 / 15 / 27 | 103 / 0 / 0 / 0 |
| hair_bang_07: sợi / cặp < 0.02 / trùng / ngoài oval | 143 / 20 / 4 / 25 | 104 / 0 / 0 / 0 |
| Tổng sợi, Share | 22,930 | 21,398 |
| B (bang_08) Exclusive: A sợi / gốc A trong oval B | 100 / 9 (hình 5b) | 47 / 0 |
| B Exclusive: cặp < 0.02 cm cả cảnh | 2,374 | 0 |

- hair_bang_08 103 = 85 gốc riêng + 18 gốc whorl (phần đĩa trên oval). Số sợi = density x diện tích skin trong oval cho
  gốc riêng; gốc whorl cộng thêm như trước, chỉ phần trên oval.
- Tổng sợi Share giảm 1,532: gốc whorl có đĩa ngoài oval bị bỏ. Câu hỏi phủ (22,930 / 99,929) là của anh, chưa đổi.
- Hình (plot từ toạ độ gốc, output 0): `fx1/pics/helen_5a_pair_share_fixed.png` (A 104, 44 gốc vùng chung; B 103, 40),
  `fx1/pics/helen_5b_pair_bang08_exclusive_fixed.png` (A 47, 0 gốc vùng chung; B 103, 40).

**Kiểm.** pytest 2149 pass / 12 skip. `accept_v03 --only territory` (`fx1/accept7/`, 121 / 131 s): 20 / 20 pass
+ 1 not_here. Bước mới của `accept_territory.py` (mục 6): cảnh theo luật, mọi lock Spread 0: 0 cặp < 0.02 cm và 0 gốc ngoài oval (gồm gốc whorl);
lock vẽ ở mép trước của scalp (oval thò ra ngoài): 0 cặp, 0 ngoài, số sợi = density x diện tích scalp trong oval; hai
lock chồng nhau, B Exclusive: 0 gốc của A trong oval B. Mục 6 đo ở rest (Shot deform tắt) và Root pull 0.

| | helen_edited | helen_v01 |
|---|---|---|
| Mọi lock Spread 0: sợi / cặp < 0.02 cm / ngoài oval | 21,398 / 0 / 0 | 21,308 / 0 / 0 |
| Lock vẽ ở mép trước (gốc cách mép 0.16 cm): sợi / density x scalp trong oval | 113 / 112.2 (0.748 của 0.943 cm²) | 113 / 112.2 |
| hair_base_10 Exclusive: gốc hair_base_07 trong oval B, Share -> Exclusive | 199 -> 0 | 199 -> 0 |

**Thấy thêm (đã sửa sau, anh chốt "Ok làm đi": mục "Sau W4: Root pull và lock dưới Exclusive").**
- Root pull to mesh kéo gốc về mesh sau khi rải (fit_root, chiếu lên region của lock): helen_v01 lưu ở 0.85, nên khi bỏ
  nướng có 11,205 cặp < 0.02 cm và 1,008 gốc ngoài oval, đều từ bước kéo (gốc cuối = fit_root; root_at của lock 16:
  0 cặp, 0 ngoài). Có nên giữ gốc Spread 0 trong oval khi Root pull > 0 không thì anh chốt.
- Lock mà mọi ô của nó bị lock Exclusive lấy (ô thô, tâm trong oval kia) ra 0 sợi, dù phần oval còn lại nằm trên ô
  viền trống: helen hair_base_07 dưới hair_base_10 (18 % oval của A ngoài oval B, A 253 -> 0 sợi). Như Goat ở W4.

**Chưa kiểm.** GUI (hình là plot từ toạ độ gốc, headless); Goat (không chạy lại); lock có lớp density.

### Sau W4: Root pull và lock dưới Exclusive (anh "Ok làm đi", qua lead 077, 2026-12-08; sandbox `t154_territory_w4/fx2/`, `fx3/`, `gui7/`)

**Sửa** (`build_hda` whorl_tag, region_cut, region_frame, root_pick, fit_root; `CACHE_NET_VERSION` ...-oval-6):
- Root pull > 0 trên lock Spread 0: fit_root không kéo gốc nữa (kéo về mesh là ra khỏi oval). root_pick dồn bố cục gốc
  về giữa oval theo Root pull (trọng số mẫu x (1 + 6 x pull x (1 - r)), r là bán kính oval chuẩn hoá): gốc vẫn trong oval,
  vẫn đều, không cặp gần.
- Lock dưới lock Exclusive giữ gốc trên phần oval không oval Exclusive nào phủ, số sợi = density x diện tích skin phần đó:
  - lock không còn ô nào (`oval_bare`: tâm mọi ô của nó nằm trong oval Exclusive) lấy các ô trong 1.5 x oval của nó
    (`region_cut`) để hairgen có skin;
  - mẫu oval được đặt cả trên ô chỉ lock Exclusive (có oval) giữ, phép thử theo từng mẫu bỏ phần trong oval Exclusive.
    Trước đó bỏ cả ô: cặp vẽ cách 0.3 cm ra A 78 gốc, density x phần trống là 95 (tìm trong GUI, sửa ngay);
  - không còn mẫu nào (`oval_empty`, vẽ cùng nét): root_pick bỏ mọi sợi (trước khi sửa Goat còn 278 sợi, 151 ngoài oval).

**Số.**

| | trước | sau |
|---|---:|---:|
| helen_v01 bỏ nướng, Root pull 0.85: gốc ngoài oval / cặp < 0.02 cm | 1,008 / 11,205 | 0 / 0 |
| helen_v01 hair_base_07 dưới hair_base_10 Exclusive: sợi (18 % oval trống, 0.1975 cm², density x = 29.6, lock whorl) | 0 | 43, 0 ngoài oval |
| GUI Helen edited, cặp vẽ cách 0.3 cm, B Exclusive: A sợi / density x phần trống (0.634 cm²) | 78 (trước sửa ô Exclusive) | 98 / 95.1 |
| GUI Goat, cặp cách 0.3 cm: A sợi / density x phần trống (0.854 cm²) | | 129 / 128.0 |
| GUI Helen edited và Goat, cùng nét: A sợi | | 0 / 0 (phần trống 0) |

- GUI (`gui7/`, Houdini GUI trên màn phụ, panel thật, Root pull 0.85 đặt trên node): mọi lock vẽ 0 gốc ngoài oval, gốc gần
  nhất 0.048-0.063 cm; 0 gốc của A trong oval B. Helen: A 143 khi Share (45 gốc trong vùng chung), 98 khi B Exclusive.
  Flipbook: `gui7/pics/helen_edited_pair_helen_shift03.png`, `goat_try_pair_goat_shift03.png`, `*_same.png`.
- Lần vẽ đầu tiên trên cảnh cũ chạy bake (`territory_bake`) lúc ghi data, nên lock vừa vẽ cũng bị đặt Spread "no limit"
  (Helen: hair_base_22 ra 61 sợi, 27 ngoài oval, vì đi đường cũ). Ngoài phạm vi việc này, chưa sửa; GUI vẽ một cặp bỏ
  đi trước rồi mới đo.

**Kiểm.** pytest 2149 pass / 12 skip. `accept_v03 --only territory` (`fx3/accept/`): 23 / 23 pass. accept_territory mục 6
đo ở Root pull của cảnh (helen_v01 0.85), thêm `exclusive_keeps_free` (A >= 0.9 x density x phần trống, <= 1.1 x khi
không whorl, 0 ngoài oval).

**Chưa kiểm.** Ca phủ một phần (cặp cách 0.3 cm) chỉ có trong GUI, chưa thành bước accept; lock có lớp density; Shot deform
bật; grooming-check cả groom.

### Sau W4: split đầu tiên trên node chưa có split (lead 077, 2026-12-08; sandbox `t155_scalp_first_draw/`)

**Lỗi.** accept_v03 `scalp_only_first_draw_splits` hỏng từ W2 (083 tìm ra, có và không có Measured như nhau): groom chỉ có
scalp, lock vẽ đầu tiên không tạo split (0 điểm), lock 1 mọc cả 95,419 sợi, Update regions cũng ra "0/2 locks, 0 skin prims".
**Nguyên nhân:** W2 cho `split_regions` đi qua `grooming_territory.update(full=True)`, mà `update` trả "none" khi node chưa
có split, kể cả khi `full`. Nên split đầu tiên không bao giờ được tạo: lock vẽ đầu của groom chỉ scalp (t151), Detect lần đầu,
Update regions trên node mới.
**Sửa:** `update` với `full` trên node chưa có split chia đủ từ đầu (`_write_full`, không có split cũ); một sửa cục bộ
(không `full`) trên node chưa có split vẫn không làm gì.
**Kiểm.** Test mới `test_a_full_split_on_a_node_with_no_split_makes_the_first_one` (hỏng khi bỏ sửa). pytest 2150 pass /
12 skip. `accept_v03 --only territory,scalp_only,crumb`: 37 pass, 1 not_here (i8, GUI). Lock vẽ đầu: split 24,320 điểm,
hai lock 143 / 142 sợi.
**Chưa kiểm.** GUI; Detect lần đầu trên groom có mesh mới (cùng đường code, chưa chạy riêng).

### Sau W4: lock vẽ đầu tiên trên cảnh chưa bake (lead 077, 2026-12-08; 083 tìm trong GUI; sandbox `t158_first_draw_bake/`)

**Lỗi.** Mở cảnh cũ (chưa bake), sửa đầu tiên là vẽ một lock: lock mới có Spread -1 (không giới hạn), không ô nào, 0 sợi
(goat_try hair_tail_07, helen_edited hair_base_22); lock vẽ thứ hai thì đúng. Có ở b3f479e, b23f527, b9e3e8a.
**Nguyên nhân** (hai chỗ trong `grooming_territory.bake`, chạy trong lần ghi của chính lock vẽ, sau khi lock đã được thêm):
- `GroomData.bake_territory` nướng mọi lock của data, cả lock mới: lớp Territory rỗng (lock mới không có trong split cũ)
  và Spread -1, nên lock không bao giờ có da;
- sửa riêng chỗ trên chưa đủ: bản ghi `territory_inputs` của bake có cả key của lock mới, nên bước cập nhật cục bộ ngay
  sau bake coi lock mới đã chia rồi (0 ô, sợi chỉ từ oval: helen_edited 43, Goat 37).
**Sửa.** `bake_territory(known)` chỉ nướng các lock split cũ có (`known` = mọi lock trong `lock_owners`); bản ghi inputs
chỉ ghi các lock đã nướng. Lock bị Exclude không có ô nào trong split cũ nên không còn được nướng (Goat: 3 / 79, đều 0
sợi): đầu ra như cũ, và nếu bật lại lock đó thì nó theo rule, không bị lớp rỗng giữ ở 0 sợi.
**Số.** Lock vẽ đầu sau khi mở: helen_edited 0 -> 143 sợi (5 ô), Goat 0 -> 142 sợi (6 ô), không còn Spread -1.
**Kiểm.**
- Test model `test_bake_leaves_a_lock_the_old_split_does_not_hold_to_the_rule`; bước accept mới
  `terr_first_draw_keeps_the_rule` (helen_edited; hỏng trên b23f527: 0 sợi, Spread -1).
- `terr_*_bake_layers` giờ đếm lock không Exclude (Helen không có lock Exclude nên số như cũ; Goat 76 = 79 - 3).
- pytest 2151 pass / 12 skip; `accept_v03 --only territory,scalp_only,crumb` 38 pass, 1 not_here (i8, GUI); chạy lại
  territory sau khi sửa check: 23 pass.
- Bake Goat bằng đúng cảnh đã lưu (out0 / out1, 0 ô khác chủ). Byte-equal so với b3f479e (`accept_v03_eq`, 1 luồng,
  cảnh `t157/work`): goat_try, helen_edited, helen_v01 cùng SHA-1, không lock nào khác.
**Chưa kiểm.** GUI; Paste / Duplicate / Detect làm sửa đầu tiên trên cảnh chưa bake (cùng đường code, chưa chạy riêng).

### t168: bake lặp, Max reach, lock vẽ copy setting, rò vào vùng Exclusive (lead 105, 2026-12-09; sandbox `t168_bang07/`)

**Bake lặp làm hỏng mọi sửa (107 tìm trên `helen_density_shade`).** Data có cờ `territory_bake` bật lại trong khi
regions đã có `territory_baked`: một bản data đọc trước lần bake và ghi lại sau nó (file trên đĩa vẫn sạch: rule 3, chưa
bake, sửa đầu tiên bake đúng). `bake()` thêm `territory_baked` lần hai, mọi `write_data` lỗi "An attribute with this name
already exists". Sửa: split đã bake thì bake lại đúng chủ mà lần bake đầu giữ (`territory_baked`), dùng lại lớp Territory /
Baked split của từng lock (`GroomData._baked_layer`), thuộc tính chỉ thêm khi chưa có, xoá cờ. Kiểm: accept_v03 territory
`terr_rebake_safe` (`accept_territory_rebake.py`, helen_v01; main lỗi ở bước 2), pytest
`test_a_second_bake_reuses_the_layers_of_the_first`.

**Max reach ẩn.** Luật Territory không đọc `max_reach_cm` (`grooming_territory`, `logic.territory_*`: không chỗ nào);
nó vẫn hiện trong Advanced và không làm gì. Giờ ẩn như Influence (`controller.HIDDEN_SETTINGS`), giá trị đã lưu giữ nguyên.

**Lock vẽ mới copy setting lock cạnh** (`logic.NEIGHBOUR_SETTINGS`): giờ là Exclusive (`territory_take`) và Root spread
(`spread_cm`), chỉ ghi chỗ khác với giá trị lock thừa hưởng. Root spread âm (không giới hạn) của lock cạnh là dấu của
bake, không copy (lock mới theo luật; `terr_first_draw_keeps_the_rule` vẫn đòi không có override spread_cm).

**Cái gì lọt vào vùng gốc của lock Exclusive hôm nay** (đo, helen_edited, hair_bang_07 Exclusive Spread 0, mọi lock khác
cùng group Share; gốc của lock khác nằm trong oval gốc của bang_07, bang_07 có 104 sợi trên 3 ô):

| Lock Share cùng group | Gốc lọt vào oval bang_07 | Lock |
|---|---|---|
| Root spread 0 | 0 | 0 |
| Root spread 1 cm | 2,363 (1,488 cũng trong oval của chính nó) | 18 |
| Không giới hạn, không mặt nạ (không phải lock bake thật) | 10,123 | 20 |

Main cho đúng số đó ở Root spread 1 cm (các sửa t168 không đụng Share). Vì sao: split cho lock Exclusive những ô có tâm
trong oval (bang_07: 3 ô) và bỏ lock Share khỏi các ô đó, nhưng lock Share có Root spread > 0 không đi đường oval
(`oval_only`): hairgen rải gốc trên ô của nó, kể cả phần ô viền nằm trong oval Exclusive, và `root_pick` đặt gốc start /
far trên cả skin (`pick_skin`), không xét oval Exclusive. Lock Spread 0 đi đường oval, bỏ mẫu trong oval Exclusive, nên 0.
Lock bake thật (không giới hạn + mặt nạ của split cũ) chỉ mọc trên ô mặt nạ trắng; ô trong oval Exclusive thì luật bỏ lock
Share. Fallback `oval_bare` (1.5 x oval) cho hairgen thêm skin để rải số sợi, nhưng gốc vẫn đặt trên mẫu oval đã bỏ phần
Exclusive. Chưa sửa (anh đang thiết kế lại chế độ chồng lấn).

**Luật chồng xếp (V1, commit riêng ca63f12, đang giữ chờ anh).** Lock Exclusive giữ phần oval của mình mà lock Exclusive
chồng lên nó (gốc nằm trong oval nhau, cùng group) đã thắng; ô đó chia density theo số chủ. Cảnh live: lock giữ dưới nửa
oval 38 -> 1, ô oval không gốc 529 -> 4, sợi 102,360 -> 102,563, bang_07 17 / 17 ô oval. Bỏ được bằng revert ca63f12.
