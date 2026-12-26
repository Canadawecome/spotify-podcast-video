# Zyphx long-form tutorial audit

- Ngày nghiên cứu: 2026-12-21
- Kênh: [Zyphx / @zyphxman](https://www.youtube.com/@zyphxman)
- 50 video dài đã được liệt kê và walkthrough bằng vidIQ. File chỉ mục kỹ thuật của toàn bộ 50 video nằm tại `Dữ liệu/zyphx_longform_index.json`. 5 video tiêu biểu được ghi timestamp chi tiết bên dưới.
- Walkthrough là phân tích quan sát từ video công khai. Nó không tạo quyền tải project, preset hoặc footage.

## Kết luận workflow lặp lại

1. **Giữ nguồn sạch trong AE**. Ẩn text, transition và watermark trước khi render trung gian.
2. **Render trung gian bitrate cao**. Tutorial 4K dùng H.264 software encoding, target 40 Mbps và maximum 50 Mbps.
3. **Upscale bằng Topaz**. Các model được nhắc gồm Starlight, Proteus và Nyx. Tham số cần kiểm thử theo từng cảnh gồm Reduce Noise, Recover Detail, Sharpen và Grain.
4. **Đưa bản upscale về AE**. Fit lại vào comp, tạo Adjustment Layer rồi áp CC và sharpen. Một số tutorial minh họa preset CC theo mood như Kingsman, Aura và Retro.
5. **Chuyển động**. Rotational Zoom dùng Z Dist 1 → 0.600 và Rotate 0 → 18, S_BlurMoCurves, Jumpsflow v3, Wrap X/Y Reflect, đặt tâm vào mặt hoặc chủ thể, rồi thêm Exposure Shake 2.
6. **Âm thanh**. Beat marker có thể tạo từ Keyframe Assistant → Convert Audio to Keyframes, sau đó kiểm tra spike và đặt marker thủ công. Muffle nhạc dùng Audio Levels khoảng -10 đến -12 dB, Bass & Treble với Treble giảm sâu và Bass điều chỉnh theo đoạn Intro, Main Beat và Outro.
7. **Tự động hóa**. Có thể chuẩn hóa thành render template, preset Topaz theo nhóm cảnh, Animation Preset cho zoom và muffle, cùng script JSX quét audio spike để rải marker.

## Video đã walkthrough

### [2mops8xQdmQ](https://www.youtube.com/watch?v=2mops8xQdmQ) — 4K High Quality Hue CC + Perfect Topaz Settings

- 00:28–00:40 chuẩn bị AE và ẩn các layer phụ.
- 00:40–00:58 render H.264 software, target 40 Mbps, max 50 Mbps.
- 00:58–01:22 Topaz với Starlight, Proteus hoặc Nyx, bật grain và chỉnh Reduce Noise, Recover Detail, Sharpen.
- 01:22–02:03 đưa lại AE, Adjustment Layer, CC và sharpen.
- 02:03–02:25 render cuối.

### [UcY-n8nqYUo](https://www.youtube.com/watch?v=UcY-n8nqYUo) — Smooth Rotational Zooms

- 00:16–00:30 S_BlurMoCurves.
- 00:31–00:53 keyframe Z Dist và Rotate.
- 00:54–01:22 Jumpsflow v3, Wrap X/Y Reflect, tâm hiệu ứng đặt vào mặt.
- 01:30–01:53 copy keyframe sang clip khác.
- 01:59–02:20 Exposure Shake 2 trên Adjustment Layer.

### [v4MdcQPsjkE](https://www.youtube.com/watch?v=v4MdcQPsjkE) — Muffle Audio

- 00:47 đánh dấu Main Beat.
- 00:51–01:05 Audio Levels khoảng -10 đến -12 dB.
- 01:06–01:37 Bass & Treble, Treble khoảng -82 đến -100, Bass 20 → 7 theo đoạn.
- 01:54–02:25 lặp lại logic cho Outro.

### [-5mck1ovfcg](https://www.youtube.com/watch?v=-5mck1ovfcg) — 4K Quality CC’s and My Whole Process

- 00:00–00:37 so sánh Kingsman CC, 4K Quality CC, Aura CC và Retro CC.
- 00:38–00:57 render trung gian bitrate cao.
- 00:58–01:05 Proteus với add noise, blur và recover detail.
- 01:06–01:42 đưa về AE, dùng Zyffix Kingsman CC và render cuối.

### [J7_WTxJgAOs](https://www.youtube.com/watch?v=J7_WTxJgAOs) — How to Mark Beats

- 00:12–00:14 Convert Audio to Keyframes.
- 00:18–00:43 mở Audio Amplitude, xem spike và đặt marker thủ công.
- 00:44–01:01 chèn clip theo marker.
- Có thể viết JSX quét spike vượt threshold và rải marker.

## Recipe cho agent

```json
{
  "pipeline": [
    "clean_source_in_ae",
    "render_intermediate_h264_40_50mbps",
    "topaz_model_by_scene",
    "reimport_upscale_to_ae",
    "apply_cc_and_sharpen_adjustment_layer",
    "beat_markers_from_audio_amplitude",
    "cut_and_rotational_zoom_on_markers",
    "muffle_music_during_dialogue_or_main_beat",
    "final_render_high_bitrate"
  ],
  "defaults": {
    "music_db": -26,
    "intermediate_target_mbps": 40,
    "intermediate_max_mbps": 50,
    "rotational_zoom": {"z_start": 1.0, "z_end": 0.6, "rotate_start": 0, "rotate_end": 18, "wrap": "reflect"},
    "audio_muffle": {"levels_db": [-10, -12], "treble_db": [-82, -100], "bass": [20, 7]}
  }
}
```

## Giới hạn và cách áp dụng

- Tên preset hoặc plugin trong walkthrough là manh mối nghiên cứu. Không tự tải/crack project của tác giả.
- Pipeline hiện có thể dùng các recipe này trên footage người dùng sở hữu hoặc đã cấp phép. Phần Topaz/AE vẫn là bước tùy chọn vì máy có thể thiếu plugin.
- Bản thay thế mã nguồn mở có thể mô phỏng zoom, CC, muffle và marker, nhưng không nên tuyên bố tương đương Topaz nếu chưa có A/B trên cùng source.

## Facebook sources

vidIQ `watch_shortform_content` đã từ chối 5 URL Facebook Reel trực tiếp với `INVALID_ARGUMENT`, và công cụ web cũng không mở được Reel. Vì vậy chưa có phân tích đáng tin cậy hoặc file tải về từ các link Facebook trong lượt này. Các trang profile reels là collection page, không phải một video cụ thể.

Không tải hoặc cắt lại video Facebook của bên thứ ba khi chưa có giấy phép. Nếu người dùng có quyền sử dụng, hãy đặt file gốc vào thư mục dự án. Agent có thể chạy recipe phía trên và xuất bản dựng riêng để so sánh.

## Nguồn thay thế có giấy phép để test

- [Pexels license](https://www.pexels.com/license/) và [fighting footage search](https://www.pexels.com/search/videos/fighting/)
- [Pixabay FAQ/license](https://pixabay.com/service/faq/?trk=article-ssr-frontend-pulse-little-text-block) và [action footage search](https://pixabay.com/videos/search/action/)
- [Blender Studio Open Movies](https://studio.blender.org/films/) có phim mở và production files
- [Blender demo files](https://www.blender.org/download/demo-files/)
- [Internet Archive public-domain video guide](https://researchguides.ben.edu/free-media/videos)

Mỗi clip vẫn cần kiểm tra license ngay tại trang asset. Không coi việc clip được chia sẻ nhiều là bằng chứng cho phép dựng lại hoặc đăng lại.

