# MONO Grooming: khảo sát thị trường (2026-12)

Câu hỏi: MONO Grooming (HDA `mono::grooming::0.1`, đang ở v0.3.x, chạy production trên Goat) có lợi thế gì trên
thị trường, và nên nhắm vào đâu?

Cách làm: tra web ngày 2026-12-08 (trang chính thức, CG Channel, Digital Production, forum SideFX / Autodesk /
Epic, Reddit, Gumroad, Orbolt), đối chiếu với `tools/fx/grooming/CLAUDE.md`, `docs/plans/grooming_v0_1.md`,
`docs/plans/grooming_v0_2.md` và `docs/changelog.md`. Mọi nguồn truy cập ngày 2026-12-08; ngày trong ngoặc là ngày
bài viết / bài đăng. Giá Gumroad hiển thị bằng VND (theo vị trí máy) nên giá USD ghi "~" là quy đổi gần đúng
(~26.000 VND/USD), cần kiểm lại trước khi dùng để định giá.

Giới hạn: không có tool spawn subagent trong session này nên em tra trực tiếp; chưa kiểm giá Maya (XGen đi kèm Maya),
giá Houdini Indie / FX năm 2026, và danh sách studio dùng Houdini groom. Các ô đó ghi "chưa kiểm".

## 1. Kết luận ngắn

Nhận định của lead **đúng phần lớn, nhưng lợi thế còn hẹp hơn nghĩ**:

1. **Ý tưởng "lock mesh → strand nằm trong lock" không mới và không độc quyền.** Animal Logic công bố đúng hướng này
   ở SIGGRAPH Asia 2023 (Hair Tubes, dùng trong production nội bộ), và **GroomLab** (miễn phí, mã nguồn mở, 2026) có
   "tube guides": tạo hình cả lock, strand nằm trong ống tới ngọn, "anime hair, locks and spikes with no mesh to
   model". Lợi thế thật của MONO Grooming là **nó chạy trong Houdini và nối thẳng vào pipeline USD/Karma của Monos**,
   không phải bản thân phương pháp.
2. **Trong Houdini, em không tìm thấy tool bán sẵn nào làm "hair mesh / lock → strand"** (Orbolt, Gumroad, Epic
   MetaHuman Groom Tools, SideFX Labs đều đi hướng guide/brush hoặc card). Đây là khoảng trống thật, nhưng nhỏ.
3. **Houdini 22 đã kéo native groom lên mạnh ở phần shot** (Guide Reduce, Guide Deform 2.0 nhanh ~50x, Configure
   Guide Deform LOP deform lúc render, không cache tóc từng frame). Ở phần deform vào shot, MONO Grooming (Point
   Deform + cache full strand) **đang đi sau** native H22 về dung lượng đĩa.
4. **Về tóc realistic, brush, sim, braid, card cho game: MONO Grooming đi sau rõ** so với XGen / Yeti / Ornatrix /
   GroomBear. Không nên cạnh tranh ở đó.
5. **Thị trường bán tool groom cho Houdini có tồn tại nhưng nhỏ**: GroomBear (Gumroad, 160 đánh giá, ~$59 / ~$159 /
   ~$499) là bằng chứng có người trả tiền; Orbolt gần như chết với tóc (8 kết quả, 0-2 đánh giá). Đối thủ miễn phí
   (GroomLab, Sisir, MetaHuman Groom Tools) đè giá.

Khuyến nghị: **giữ in-house làm lợi thế sản xuất là giá trị cao nhất lúc này**; nếu muốn bán, chỉ Gumroad, giá
GroomBear-tier, và chỉ sau khi có chế độ chạy không cần Monos, tài liệu, nhân vật demo và hỗ trợ 2 bản Houdini.

## 2. Bảng so sánh

| Tool | Host | Giá / licence | Workflow | Stylized / realistic | Xuất ra | Deform vào shot | Ai dùng |
|---|---|---|---|---|---|---|---|
| **MONO Grooming** (của mình) | Houdini (H22 là bản đang test) | In-house, không bán | **Lock mesh**: artist model / vẽ lock, strand mọc đúng trong tiết diện từng lock từ oval chân; density layer vẽ tay (v0.2a), vẽ lại lock và control point (v0.2b) | Stylized lock-based | USD publish vào `04_grooming/publish/vNNN/` (full strand) cho Karma | Point Deform theo hair mesh animate, cache per shot, MonoFX Loader nạp vào shot | Monos: Goat (production), test Helen, AOV characters |
| XGen (Interactive Groom) | Maya | Đi kèm Maya (giá Maya: chưa kiểm) | Guide / brush, procedural modifier | Realistic là chính | Alembic cache; USD qua renderer, có giới hạn | Qua guide / sim Maya | Phổ biến trong Maya; người dùng than crash, file .xgen vỡ khi đổi tên surface |
| Yeti 5.2 | Maya (C++ Evaluation SDK) | Indie $289 vĩnh viễn hoặc $209/năm (doanh thu < $100k); Studio $699 hoặc $499/năm, floating, 1 interactive + 5 render | Node graph procedural, layer, không phụ thuộc topology | Cả hai, mạnh ở fur / feather | Arnold, Redshift, RenderMan, V-Ray, Unreal | Graph, cache | The Amazing Maurice, Guardians of the Galaxy, Sandy Cheeks Movie |
| Ornatrix (Maya 5, Max 9, C4D 4, UE) | Maya, 3ds Max, Cinema 4D, Unreal. **Không có bản Houdini** | Maya: $649 vĩnh viễn, $59/tháng, $504/năm; C4D: $649, $50/tháng, $420/năm; miễn phí cho trường / SV từ 2025-09 | Modifier stack, brush + parametric, graft groom; **đổi mesh strip thành hair** | Cả hai | Alembic, Arnold / Corona / Redshift, mesh card cho game, groom_color sang UE | Moov physics | Game và VFX (CG Channel) |
| Houdini native (Hair Generate, Guide Groom, Hair Clump, Guide Process; H22: Guide Reduce, Guide Deform 2.0, Configure Guide Deform LOP) | Houdini | Có sẵn trong Houdini (giá Houdini: chưa kiểm) | Guide-based, brush, node | Realistic / fur là chính | USD, Karma, Hydra procedural | **H22: deform lúc render, không cache tóc theo frame** | Studio Houdini (danh sách cụ thể: chưa kiểm) |
| GroomBear 1.2.63 | Houdini 17.5 → 22.0 | ~$59 Indie (hdalc, 1 máy), ~$159 FX (5 máy), ~$499 Studio (không giới hạn trong tổ chức) | Brush trên guide (18 loại brush), node Cards (guide → plane / feather / tube) | Mạnh fur ngắn, có tóc dài | Theo Houdini | Theo Houdini | 160 đánh giá, 98% 5 sao |
| Epic MetaHuman Groom Tools | Houdini (HDA, cần H21) | Miễn phí (Epic) | Parametric hairstyle generator, braid / bun / cornrow | Realistic MetaHuman | Groom Exporter sang Unreal | Unreal groom binding | Người làm MetaHuman |
| GroomLab 0.54.0 | Maya 2022 (2023-2027 beta), app riêng, Blender beta | **Miễn phí, Apache-2.0**, early access | Guide phân cấp kiểu Tonic + graph kiểu Yeti; **tube guides cho lock / anime** | Cả hai | Arnold, V-Ray, RenderMan; xuất Unreal, Unity, glTF, Alembic, USD | Sim guide, guide cache từ Houdini | Mới (2026) |
| Sisir (beta) | App riêng | Miễn phí, kể cả thương mại | Vẽ guide lên OBJ, slider clump / frizz, mask, layer | Realistic | PLY guide, Alembic hair; script cho Max / Blender / Maya | Không | Mới (2026-07) |
| GS CurveTools v2 | Maya | $24.99 | Card / tube theo curve, braid | Card cho game, stylized | Mesh | Không | Artist game |
| Blender hair curves (native) | Blender | Miễn phí | Geometry Nodes hair nodes, Generate Hair Curves | Cả hai | Theo Blender | Theo Blender | Blender |
| Hair Tool (Blender) | Blender 5.2 | ~$52 Standard, ~$200 Studio 2-6, ~$350 Studio 7-15 | Hair card, bake texture, UV, bone | Card / stylized | Mesh | Bone jiggle | 1013 đánh giá, 4.9 |
| Hair Net 1.0 (Blender) | Blender | Miễn phí | **Đổi mesh / curve proxy thành particle hair** | Stylized | Theo Blender | Theo Blender | Fork của add-on 13 năm tuổi |
| HairMesh 1.2 (Blender) | Blender 5.1+ | Miễn phí (GitHub) | Vẽ curve → tường → lock → quad mesh | Anime / stylized | **Mesh, không phải strand** | Không | Port của Stylized HairMesh Creator |
| Unreal groom import | Unreal 5.8-5.9 | Có sẵn | Nhập groom | Cả hai | Alembic groom schema; USD cần BasisCurves + GroomAPI | Groom Binding, Groom Cache | Game, virtual production |

## 3. Phát hiện chi tiết, có nguồn

### 3.1 Hướng lock / mesh → strand đã có người làm

- Animal Logic, **"Hair Tubes: Stylized Hair from Polygonal Meshes of Arbitrary Topology"**, SIGGRAPH Asia 2023:
  sinh bó tóc từ một mesh định hình bên ngoài, phân bố tóc trong thể tích mesh, có ví dụ production thật
  ([Animal Logic](https://animallogic.com/technology/publications/hair-tubes/),
  [ACM DL](https://dl.acm.org/doi/10.1145/3610543.3626157), 2023-12). Đây là tool nội bộ, không bán.
- **GroomLab** 0.54.0: miễn phí, Apache-2.0; "Tube guides: shape whole locks ... strands stay inside to the tip:
  anime hair, locks and spikes with no mesh to model"; chạy trong Maya, app riêng, Blender beta; xuất USD, Alembic,
  Unreal, Unity; nhận guide sim từ Houdini qua Guide Cache ([getgroomlab.com](https://www.getgroomlab.com/), 2026;
  [GitHub](https://github.com/thekesslereffect/groomlab)). Đây là đối thủ gần nhất về ý tưởng, và nó miễn phí.
- Ornatrix C4D 4 có "convert mesh strips into Ornatrix hair"
  ([CG Channel, 2026-08-12](https://www.cgchannel.com/2026/08/ephere-releases-ornatrix-4-for-cinema-4d/)).
- Blender: Hair Net 1.0 đổi proxy mesh / curve thành particle hair, miễn phí
  ([Blender Extensions, 2026-07-05](https://extensions.blender.org/add-ons/hair-net/)); HairMesh làm ngược lại, vẽ
  curve thành lock mesh anime ([GitHub riel-gab/hairmesh](https://github.com/riel-gab/hairmesh), v1.2.0). HairMesh
  có thể là đầu vào cho MONO Grooming nếu sau này có cầu Blender → Houdini.
- Nghiên cứu cùng họ: hair meshes cho real-time ([SIGGRAPH 2024](https://dl.acm.org/doi/10.1145/3641519.3657521)).

Hệ quả: không có gì để "giữ bí mật" về phương pháp. Giá trị nằm ở chất lượng chi tiết (region đóng băng, đếm strand
theo tiết diện lock, partial cook per lock: sửa một lock ~1 s trên Helen theo `tools/fx/grooming/CLAUDE.md`) và
pipeline.

### 3.2 Houdini native đang tiến nhanh, nhất là phần shot

- Houdini 22: Guide Reduce SOP (OpenCL) chọn 100-200 guide từ groom tĩnh bất kỳ; Guide Deform 2.0 nhanh ~50x với
  Preserve Shape / Preserve Clumps; Shot Sculpt hỗ trợ curve và guide; Hair Generate "Blend in Skin Space";
  **Configure Guide Deform LOP tính deform lúc render bằng Hydra procedural, không ghi tóc từng frame ra đĩa**
  ([Digital Production, 2026-06-23](https://digitalproduction.com/2026/06/23/here-comes-houdini-22/);
  [SideFX What's New H22](https://www.sidefx.com/products/whats-new-in-h22/)).
- Houdini 21: brush groom có GPU hỗ trợ, self-collision tóc tốt hơn
  ([Digital Production, 2025-08-26](https://digitalproduction.com/2025/08/26/houdini-21-finally-lands-the-buzz-is-over-time-to-actually-use-it/)).
- So sánh: MONO Grooming publish full strand và Point Deform trong shot, vì Karma hair procedural không tái tạo được
  clump / frizz (`tools/fx/grooming/CLAUDE.md`, mục Shots). H22 giải bài toán dung lượng theo cách khác; đáng thử xem
  groom của mình có đi qua Guide Reduce + Configure Guide Deform LOP được không.
- Điểm yếu của native mà MONO Grooming tránh được: sửa node phía trên Guide Groom làm mất nét brush, "you have to plan
  the groom perfectly from the beginning" ([SideFX forum, 2023-04-14](https://www.sidefx.com/forum/topic/89864/)).
  MONO Grooming giữ chỉnh sửa dạng layer trên kết quả tự động (density layer, edit point), nên ít bị vậy hơn.

### 3.3 Tool trả phí trong Maya / C4D / Max: giá và than phiền

- Yeti 5.2: Indie $289 hoặc $209/năm, Studio $699 hoặc $499/năm; Maya 2024+, Windows / Linux; credits The Amazing
  Maurice, Guardians of the Galaxy ([CG Channel, cập nhật 2025-12-11](https://www.cgchannel.com/2025/03/peregrine-labs-ships-yeti-5/);
  [Peregrine Labs](https://peregrinelabs.com/products/yeti)).
- Ornatrix Maya 5: $649 vĩnh viễn, $59/tháng, $504/năm ([CG Channel, 2025-09-02](https://www.cgchannel.com/2025/09/ephere-releases-ornatrix-maya-5/));
  miễn phí cho trường và sinh viên ([CG Channel tag, 2025-09-28](https://www.cgchannel.com/tag/ornatrix/)). Host:
  Max, Maya, C4D, Unreal, không có Houdini; người dùng Houdini phải chuyển guide bằng tay
  ([ví dụ ArtStation](https://www.artstation.com/artwork/29Qk9a)).
- XGen: crash khi tạo groom ([Reddit r/Maya, 2021-12](https://www.reddit.com/r/Maya/comments/rc3i8h/xgen_crashing_in_maya_2022_how_to_fix_this_andor/)),
  crash khi dùng comb ([Autodesk forum, 2021](https://forums.autodesk.com/t5/maya-dynamics/xgen-interactive-grooming-tools-cause-maya-to-crash/td-p/10573816)),
  file .xgen vỡ khi đổi tên surface ([ArtStation blog](https://jona.artstation.com/blog/X7mM/one-way-to-avoid-xgen-files-in-maya-breaking-and-crashing-how-to-rename-xgen-surfaces)),
  khó đóng gói ra USD tự chứa ([Autodesk forum, 2022](https://forums.autodesk.com/t5/arnold-for-maya-forum/xgen-to-usd-ass-workflow/td-p/11044648)).
  Một người dùng viết công cụ groom native của Maya "arnt under development" và khuyên học Houdini
  ([Autodesk forum, 2024](https://forums.autodesk.com/t5/maya-forum/which-is-better-xgen-or-yeti/td-p/12578078)).
  Đây là ý kiến cá nhân, không phải tuyên bố của Autodesk.

### 3.4 Trong Houdini: ai bán gì

- **GroomBear** là tool groom bán chạy nhất em thấy cho Houdini: 160 đánh giá (98% 5 sao), hỗ trợ Houdini 17.5 tới
  22.0.368, ba gói Indie (hdalc, 1 máy) / FX (5 máy) / Studio (không giới hạn), 18 loại brush, node Cards
  ([Gumroad](https://kwac.gumroad.com/l/groombear)). Reddit: "Houdini + Groombear is a great combo"
  ([r/vfx, 2023](https://www.reddit.com/r/vfx/comments/13wqvep/houdini_grooming_or_xgen/)). GroomBear làm guide /
  brush, không làm lock mesh → strand: không trùng trực tiếp.
- **Epic MetaHuman Groom Tools**: bộ HDA miễn phí cho Houdini, tạo groom strand cho MetaHuman, braid / bun /
  cornrow, exporter sang Unreal ([Epic docs](https://dev.epicgames.com/documentation/en-us/metahuman/groom-tools)).
- **Orbolt**: tìm "hair" chỉ ra 8 asset, đều 0-2 đánh giá ([Orbolt](https://www.orbolt.com/search/?q=hair),
  2026-12-08). Kênh này gần như không có người mua tool tóc.
- Các HDA lẻ: Groom deformer ~$22 trên ArtStation / Gumroad
  ([Gumroad](https://msamiirr.gumroad.com/l/groomdeformerhda)); SideFX có Hair Card Generate sẵn
  ([SideFX docs](https://www.sidefx.com/docs/houdini/nodes/sop/haircardgen.html)).

### 3.5 Unreal

- Unreal nhập groom từ Alembic theo schema riêng, gắn vào skeletal mesh bằng Groom Binding, có Groom Cache
  ([Epic docs](https://dev.epicgames.com/documentation/en-us/unreal-engine/importing-grooms-into-unreal-engine)).
- Nhập từ USD cần BasisCurves với schema GroomAPI riêng của Epic, chỉ trong editor, USD native chỉ giữ vị trí đỉnh
  ([Epic forum, 2026-04-08](https://forums.unrealengine.com/t/how-does-the-usd-stage-need-to-be-structured-to-get-groom-assets-to-import/2794442)).
  Groom xuất từ Houdini dễ vô hình nếu thiếu `groom_width` / `groom_color`
  ([Epic forum](https://forums.unrealengine.com/t/alembic-groom-imports-but-is-invisible-in-unreal-engine-5/2438592)).
- MONO Grooming chưa có xuất Unreal (ghi rõ "Not in v0.1" trong contract). Nếu muốn có khách game, đây là việc phải làm.

### 3.6 Tool miễn phí mới năm 2026 đè giá

- Sisir: groomer guide-based độc lập, miễn phí cả thương mại, xuất PLY + Alembic
  ([CG Channel, 2026-07-22](https://www.cgchannel.com/2026/07/sisir-is-a-promising-new-free-standalone-hair-grooming-tool/)).
- GroomLab: miễn phí, mã nguồn mở, có tube guides (mục 3.1).
- Blender Hair Tool: ~$52, 1013 đánh giá; người dùng khen nhưng than "steep learning curve"
  ([Gumroad](https://bartoszstyperek.gumroad.com/l/hairtool)).

## 4. MONO Grooming đứng ở đâu

| Mặt | Vị trí | Lý do |
|---|---|---|
| Groom stylized theo lock trong Houdini | **Đi trước** (trong Houdini) | Không thấy tool Houdini bán sẵn nào làm lock mesh → strand; native và GroomBear đi hướng guide / brush |
| Nối pipeline (publish USD có version, không ghi đè, MonoFX Loader, deform theo shot, Karma) | **Đi trước** cho Monos | Trọn vòng asset → shot; nhưng chỉ có giá trị với ai dùng Monos |
| Tốc độ chỉnh sửa | **Ngang hoặc hơn** | Partial cook per lock: sửa 1 lock ~1 s, ẩn ~0,3 s trên Helen (61 lock, ~119k strand) |
| Không phá chỉnh sửa khi đổi đầu vào | **Hơn native** | Kết quả tự động là lớp nền, chỉnh tay là layer trên (density layer, edit point); native Guide Groom mất nét brush khi đổi phía trên |
| Density mask, vẽ lại lock | **Ngang** | Có ở v0.2a / v0.2b; mọi tool lớn đều có mask và guide editing |
| Phương pháp lock / tube | **Ngang**, không độc quyền | Hair Tubes (2023), GroomLab tube guides (2026, miễn phí) |
| Deform vào shot, dung lượng | **Sau H22** | Mình cache full strand + Point Deform; H22 deform lúc render từ 100-200 guide |
| Brush comb / cut / length | **Sau** | v0.2c chưa làm; GroomBear 18 brush, XGen / Yeti / Ornatrix đầy đủ |
| Tóc realistic mịn, fur, feather, braid | **Sau xa** | Không phải mục tiêu của tool |
| Sim, collision | **Sau xa** | Chỉ theo hair mesh animate; không có sim |
| Card / mesh cho game, xuất Unreal | **Chưa có** | Ornatrix, Hair Tool, GS CurveTools, MetaHuman Groom Tools, GroomLab đều có |
| Host | **Hẹp** | Chỉ Houdini; đối thủ miễn phí chạy Maya / Blender / app riêng |
| Tài liệu, người dùng ngoài, hỗ trợ nhiều bản Houdini | **Chưa có** | Tài liệu là ghi chú dev tiếng Anh; GroomBear hỗ trợ H17.5-H22 |

## 5. Bán hay dùng ở đâu, giá bao nhiêu, cần gì trước

**Kênh**:
- In-house (Monos): giá trị cao nhất, đã có Goat; mọi tính năng làm ra là dùng ngay.
- Gumroad: kênh duy nhất có bằng chứng bán được tool groom Houdini (GroomBear). Gumroad hỗ trợ giá theo sức mua
  (Hair Tool giảm 45% cho VN), hợp với thị trường châu Á.
- Orbolt: không nên, gần như không có người mua tool tóc.
- Studio licence / dịch vụ: hợp khi có studio làm phim stylized dùng Houdini + Karma và muốn cả pipeline; đó là bán
  dịch vụ tích hợp hơn là bán HDA.

**Khoảng giá** (neo theo đối thủ): Indie ~$49-79 (hdalc, 1 máy), Pro ~$149-199 (vài máy), Studio ~$499+. Thấp hơn
Yeti Indie ($289) và Ornatrix ($649) vì chỉ phủ một ngách; ngang GroomBear. Đối thủ miễn phí (GroomLab, Sisir,
MetaHuman Groom Tools) làm khó việc đẩy giá cao hơn.

**Phải có trước khi bán**:
1. Chế độ chạy không cần Monos: publish ra đường dẫn tuỳ chọn, không phụ thuộc `04_grooming/publish/vNNN/`, không
   cần MonoFX Loader.
2. Hỗ trợ ít nhất Houdini 21.0 và 22.0, có bản hdalc cho Indie (GroomBear ship cả `.hdalc` và `.hda`).
3. Tài liệu cho artist (help page trong Houdini, video 10 phút), không phải ghi chú dev.
4. Nhân vật demo của mình (không dùng Goat hay nhân vật khách hàng / AOV khi chưa có quyền).
5. Kênh hỗ trợ (Discord), chính sách cập nhật.
6. Nên có: xuất Alembic groom cho Unreal (`groom_width`, `groom_color`), và thử nối với Guide Reduce / Configure
   Guide Deform của H22 thay cho cache full strand.
7. Rủi ro cần cân: code Python của adapter nằm ngoài HDA nên dễ đọc; một SideFX release có thể làm bản native của ý
   tưởng này; GroomLab miễn phí có thể thêm Houdini.

## 6. Khuyến nghị, xếp theo giá trị

1. **Giữ in-house, đầu tư theo nhu cầu production** (giá trị cao nhất, rủi ro thấp nhất). Lợi thế thật là tool khớp
   pipeline Monos; bán ra thì mất đúng phần đó.
2. **Thử nối groom MONO vào đường deform của Houdini 22** (Guide Reduce + Guide Deform 2.0 / Configure Guide Deform
   LOP) để bỏ cache full strand mỗi shot. Đây là chỗ native đã vượt, và lợi trực tiếp cho dung lượng shot.
3. **Hoàn thiện v0.2c brush** trước khi nghĩ tới bán: thiếu brush là khoảng cách lớn nhất so với GroomBear và native.
4. **Nếu muốn bán**: Gumroad, giá ~$49-79 / ~$149-199 / ~$499, sau khi có 6 điều ở mục 5. Định vị hẹp và trung
   thực: "stylized lock-based hair for Houdini + Karma: model the locks, get the strands", không quảng cáo realistic.
5. **Studio licence / dịch vụ** chỉ khi có khách cụ thể hỏi; không nên đầu tư trước.
