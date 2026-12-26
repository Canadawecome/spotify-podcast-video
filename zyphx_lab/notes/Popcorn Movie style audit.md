# Popcorn Movie style audit

- Kênh: [Popcorn Movie](https://www.youtube.com/@PopcornMovie666)
- Video mẫu: [Iron Man's Cool Little Gadgets](https://www.youtube.com/watch?v=OILGk13vzDQ)
- vidIQ đã walkthrough mẫu và 4 Shorts đối chiếu gồm Iron Man Mark 7, Thor hammer, Shang-Chi và Spider-Man.

## Công thức quan sát được

1. Header POV ở vùng trên cùng, mở bằng hành động hoặc câu thoại đắt giá trong 1–2 giây.
2. Story-driven highlight. Phần đầu giữ thoại và setup khoảng 1,5–3 giây mỗi shot. Phần combat và outro rút xuống khoảng 0,5–1 giây mỗi shot.
3. Reframe 16:9 hoặc 2.39:1 sang 9:16. Giữ mặt, bàn tay, vũ khí hoặc HUD ở tâm bằng pan/scan.
4. Dynamic zoom 105–115%, micro-shake ở impact, hard cut là chuyển cảnh chính. Flash trắng, fast zoom hoặc directional blur dùng ở mốc phân đoạn.
5. Color look thiên teal-orange hoặc cold steel. Contrast cao, blacks sâu, highlights rực, saturation chọn lọc cho kim loại, HUD, tia lửa.
6. Subtitle sans-serif in hoa, glow/shadow nhẹ, đổi màu từ khóa theo câu thoại. Watermark nhỏ ở đáy.
7. Giữ thoại và SFX gốc rõ ràng. BGM thấp trong đoạn thoại, đẩy ở outro. Whoosh, impact, metallic hit và HUD cue được nâng rõ hơn.
8. Upscale/sharpen được suy luận từ viền kim loại, tóc, da và HUD. Chưa có bằng chứng trực tiếp về model cụ thể. Bản open-source sẽ dùng Real-ESRGAN-video hoặc SeedVR2 nếu máy đủ VRAM, kèm temporal consistency và unsharp nhẹ.

## Recipe hybrid đã chạy

- `POV header` + `story-driven setup` của Popcorn Movie.
- `micro-cut`, native blur/flash, contrast/sharpen và beat SFX theo recipe Zyphx.
- Open-source pass dùng FFmpeg crop/pan, captions ASS, unsharp, Lanczos 2x và local SFX.
- Output 9:16 2160×3840.

## Tệp test

`C:\Users\ADMIN\Desktop\Zyphx Research Test\Pexels Action\Pexels Action - Popcorn Zyphx hybrid 4K.mp4`

Nguồn test là clip Pexels đã dùng ở pass trước. Đây là footage có license để xử lý. Không tải footage từ các kênh YouTube hoặc Facebook bên thứ ba để cắt lại.

## Giới hạn

Phần upscale test hiện dùng Lanczos + unsharp. Nó chưa gọi Real-ESRGAN hoặc SeedVR2 vì model chưa được cài trong phiên này. Kết quả này là baseline tự động để so recipe trước khi thêm model temporal.

## Plugin mã nguồn mở mới

- `Codex/open_popcorn_plugins.py` chứa các helper `reframe_9x16`, `cinematic_detail`, `white_flash`, `karaoke_ass` và `plugin_stack`.
- `Codex/open_popcorn_render.py` gọi trực tiếp các helper trên để render video test.
- Output mới: `C:\Users\ADMIN\Desktop\Zyphx Research Test\Pexels Action\Pexels Action - Open plugins 4K v2.mp4`
- Kiểm tra đầu ra: 2160×3840, 25 fps, 9.08 giây.
