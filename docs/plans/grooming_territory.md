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
