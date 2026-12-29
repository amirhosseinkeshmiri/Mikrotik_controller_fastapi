## MikroTik HotSpot Manager 2.0.0-rc.3 • Demo

Build / کامیت ساخت — `@SHA@`

گزارش باز با بازخوانی خودکار به‌روز می‌شود. تغییر نشست‌های منطبق با افزایش حساب تطبیق داده می‌شود. نخستین نمونه مبناست و هم‌پوشانی نامعلوم ممکن است باعث کم‌شماری شود. در کاربران، دوبار کلیک برای ویرایش و راست کلیک برای جزئیات است. برنامهٔ قبلی را ببندید و پس از شروع ثبت زنده از اجرای نسخهٔ قدیمی روی همان پایگاه خودداری کنید.

Live reports reconcile matched session growth with account changes. The first reading is a baseline. Ambiguous overlap can undercount. Double-click to edit, right-click for details. Close the prior version and avoid switching back on the same live database.

**فارسی** — پیش‌نسخهٔ عمومی برای آزمون با روتر واقعی. دروازهٔ A گذشت. دروازهٔ B، مقایسه با WinBox، شمارنده‌ها، سهمیه، سرعت، بازنشانی و پذیرش فیزیکی هنوز تأیید نشده‌اند. برای محیط تولید تأیید نشده است.

- پیش از به‌روزرسانی، پشتیبان رمزدار بگیرید و برنامه را ببندید. نسخهٔ قبلی و Demo از همان داده و تنظیمات استفاده می‌کنند. نسخه‌های خودکار و ایمنی بدون رمز هستند.
- ویندوز x64، آزمون‌شده روی اجراکنندهٔ Windows Server 2025. فایل Setup را با حساب معمولی اجرا کنید. بسته امضای تجاری ندارد. ممکن است SmartScreen هشدار دهد. حفاظت سیستم را غیرفعال نکنید.
- لینوکس x86-64، مبنای پشتیبانی Ubuntu 24.04 با glibc 2.39 و نشست گرافیکی X11 یا XWayland. آزمون مستقل روی Debian یا سایر توزیع‌ها انجام نشده است. یکی از دو قالب را انتخاب کنید. اگر FUSE 2 در دسترس نیست از گزینهٔ استخراج و اجرا استفاده کنید. در DEB فقط نصب بسته به دسترسی مدیر نیاز دارد.
- برای ذخیرهٔ امن رمز، سرویس Secret Service مانند GNOME Keyring بازشده در نشست D-Bus لازم است. در نبود خزانه، رمز را هنگام اتصال وارد کنید. رمز در فایل متنی ذخیره نمی‌شود. API-SSL و HTTPS REST گواهی معتبر می‌خواهند. API ساده بدون رمزنگاری و فقط با تأیید شماست. کپی پروفایل و بازنشانی در API تأیید نشده و غیرفعال است. کشف فیزیکی لینوکس موفق بود. اتصال و کشف ویندوز هنوز نیاز به آزمون دارند.
- پیش از اجرا هش فایل خود را با سطر مربوط در SHA256SUMS مطابقت دهید. فرمان‌های زیر را در پوشهٔ دریافت اجرا کنید.

**English** — Public prerelease for real-router testing. Gate A passed. Gate B is pending physical discovery, traffic timing, quota, profile-copy, reset and portability checks. Not approved for production. Back up first and close the app. Existing V2 data and settings are reused. Automatic and safety copies are unencrypted.

Windows x64 (tested on Windows Server 2025 runner): run Setup as the current user. Unsigned installer, SmartScreen may warn. Keep protections enabled. Linux x86-64: tested baseline Ubuntu 24.04, glibc 2.39, X11/XWayland. Debian and other distributions have not been independently tested. Use either package. Install DEB with apt and launch from the desktop as a normal user. AppImage can use FUSE 2 or extract-and-run. Saved passwords require an unlocked Secret Service provider on the session D-Bus. Enter credentials manually if unavailable. No plaintext fallback. RouterOS 7 API-SSL and HTTPS REST require verified TLS. Plain API exposes credentials and requires confirmation. API profile copying and reset are disabled pending verification. Linux physical discovery succeeded. Windows discovery and management still need field tests.

Compare your binary's SHA256 with SHA256SUMS before running. The Linux check below verifies the downloaded files.

```powershell
Get-FileHash -Algorithm SHA256 .\MikroTik-HotSpot-Manager-Demo-Windows-x64-Setup.exe
Get-Content .\SHA256SUMS
```

```sh
sha256sum --ignore-missing -c SHA256SUMS
chmod +x MikroTik-HotSpot-Manager-Demo-Linux-x64.AppImage
./MikroTik-HotSpot-Manager-Demo-Linux-x64.AppImage
# Without FUSE
./MikroTik-HotSpot-Manager-Demo-Linux-x64.AppImage --appimage-extract-and-run
# Alternative installation on Ubuntu
sudo apt install ./MikroTik-HotSpot-Manager-Demo-Linux-amd64.deb
```
