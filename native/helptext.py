VERSION = "2.0.0-rc.3"
GUIDE = (
    """نصب و شروع
نصب‌کنندهٔ x64 را برای حساب خود اجرا کنید. نصب مجدد و حذف برنامه دادهٔ محلی را نگه می‌دارند. این نسخه آزمایشی است. تطبیق با WinBox و رفتار شمارنده‌ها روی دستگاه واقعی هنوز تأیید نشده است.

کشف
کارت متصل به شبکهٔ مجاز را انتخاب کنید. «شروع» درخواست MNDP می‌فرستد. «فقط شنود» را پیش از شروع برای دریافت غیرفعال بزنید. شنود تا «توقف» ادامه دارد. پس از تغییر شبکه بازخوانی کنید. اگر نتیجه‌ای نیست، WinBox و شنوندهٔ دیگر UDP 5678 را ببندید، کارت فیزیکی و شبکهٔ محلی مشترک و مجاز بودن کشف را بررسی کنید. گزارش تشخیصی را ذخیره کنید. فایروال را خاموش نکنید.

اتصال امن
روی ردیف دوبار کلیک و هویت را مستقل تأیید کنید. ابتدا در ترمینال روتر فقط وضعیت را بخوانید.
 /ip service print detail where name="www-ssl"
 /ip service print detail where name="api-ssl"
 /ip service print detail where name="api"
علامت X یا disabled=yes یعنی سرویس غیرفعال است. پورت، نشانی مجاز و گواهی را بررسی کنید. HTTPS REST با www-ssl معمولاً ۴۴۳ و API-SSL با گواهی ۸۷۲۹ است. برای اعتماد خصوصی پس از تطبیق مستقل، فایل PEM عمومی را در «گواهی اعتماد» انتخاب کنید. کلیک مجدد آن را پاک می‌کند. API ساده روی ۸۷۲۸ رمز و ترافیک را آشکار می‌کند. برای API مجوز api و read و فقط برای تغییر مجاز write لازم است. پورت باز سرویس را اثبات نمی‌کند. ۸۲۹۱ صرفاً جهت اطلاع است. هیچ سرویس مدیریتی را در اینترنت عمومی منتشر نکنید. برای API کپی پروفایل سرعت و بازنشانی غیرفعال‌اند. قبل از پیوند تاریخچه، هویت و شناسهٔ دستگاه را مستقل بررسی کنید. MAC و پروتکل WinBox برای ورود پشتیبانی نمی‌شوند. مدیر شبکه باید www-ssl و دسترسی REST محدود به میزبان‌های مجاز را آماده کند. نام یا IP باید در SAN گواهی معتبر باشد. ساعت را بررسی و فقط پس از تطبیق مستقل اثر انگشت، مرجع صادرکننده را در مخزن اعتماد سیستم نصب کنید. برای گواهی خودامضا اعتماد صریح لازم است. حساب محدود با rest-api و read برای مشاهده، و write فقط برای تغییرات مجاز لازم است. خطای ۴۰۱ یعنی اطلاعات ورود و ۴۰۳ یعنی مجوز را بررسی کنید. رمز ذخیره‌شده فقط در خزانهٔ سیستم است. برای حذف آن پیش از حذف برنامه از فراموشی رمز استفاده کنید.

کاربران و نشست‌ها
در کاربران جستجو و فیلتر کنید. دوبار کلیک برای ویرایش و راست کلیک برای جزئیات است. وضعیت آنلاین با مجاز بودن متفاوت است. پیش از هر تأیید، روتر، نام، شمارهٔ حساب و نشست را تطبیق دهید. غیرفعال‌سازی به‌تنهایی تضمین قطع نشست نیست. برای سهمیه، زمان و سرعت از ویرایش و واحدهای فرم استفاده کنید. ∞ نامحدود و — نامعلوم است. تغییر سرعت به ساخت کپی پروفایل وابسته است و ممکن است به اتصال مجدد نیاز داشته باشد. پروفایل مشترک را تغییر ندهید. بازنشانی شمارنده فقط با مجوز و ترجیحاً آفلاین انجام شود. تاریخچه باقی می‌ماند. در نتیجهٔ نامعلوم عملیات را تکرار نکنید.

حسابداری و گزارش
اولین مشاهده مبناست. افزایش نشست و حساب در هر جهت تطبیق داده می‌شود. هر KiB برابر ۱۰۲۴ بایت است. وقفه، تغییر هویت یا بازنشانی باعث پوشش ناقص یا نامطمئن می‌شود. در گزارش آفلاین تاریخ سال-ماه-روز وارد کنید. ابتدا و انتهای دلخواه شامل هر دو روز است. اختلاف عبوری از مرز جداست. جمع فقط سهم معلوم است. جستجو پیش از خروجی CSV یا XLSX روی جمع اعمال می‌شود.

پشتیبان و انتقال
فضای آزاد و سلامت را بررسی کنید. مقصد و دوره را اعمال کنید. زمان‌بندی فقط هنگام اجرای برنامه فعال است. نسخه‌های خودکار و ایمنی بدون رمز هستند. برای انتقال، نسخهٔ دستی رمزدار hsm بسازید و رمز را جدا نگه دارید. رمز قابل بازیابی نیست. فقط فایل مورد اعتماد را در مقصد انتخاب کنید، زمان و مشخصات را بخوانید و جایگزینی را تأیید کنید. بازیابی ادغام نیست. نسخهٔ ایمنی محلی ساخته می‌شود. رمز روتر را دوباره وارد کنید. اولین مشاهده مبنای تازه است. سقف تصویر ۶۳ GiB است. بهینه‌سازی کاهش اندازه را تضمین نمی‌کند.""",
    """Installation and discovery
Install x64 for the current user. Uninstall preserves local data. This candidate awaits physical validation. Select the authorized LAN adapter and Start for active MNDP, or select Passive only first. Stop ends listening. Refresh after network changes. Close competing UDP 5678 listeners, check the selected LAN and discovery permissions and export diagnostics. Keep the firewall enabled.

Secure login
Double-click a neighbor and independently verify identity. Read services first:
 /ip service print detail where name="www-ssl"
 /ip service print detail where name="api-ssl"
 /ip service print detail where name="api"
X or disabled=yes indicates a disabled service. Check allowed source, port and certificate. HTTPS REST uses www-ssl (443). API-SSL (8729) requires a valid certificate. Select a verified public PEM under Trusted CA and click again to clear it. API (8728) exposes credentials and traffic. API requires api and read, plus write only for approved changes. Profile copying and resets are disabled on native API. Verify physical identity separately before linking history. TCP reachability does not prove service type. WinBox 8291 is informational only. Never expose management to the public Internet. Ask the administrator to restrict www-ssl to trusted hosts. Use a valid certificate with a matching DNS or IP SAN. Verify the issuer independently before configuring OS trust, including explicit trust for self-signed certificates. Check clock, rest-api and read permissions. Grant write only for approved changes. Check credentials for 401 and privileges for 403. Forget saved passwords before uninstall if desired. MAC login and WinBox management are unavailable.

Users and sessions
Double-click to edit. Right-click for details. Online status and access are independent. Verify router, account and session IDs before confirming. Disabling may leave sessions active. Edit quotas, uptime and speed using the units shown. ∞ means unlimited and — unknown. Profile copying and live changes need device validation. Never change shared production profiles. Prefer offline resets. History survives reset. Do not retry uncertain operations.

Reports
The first sample is a baseline. Session and account increments are reconciled per direction. 1 KiB = 1024 bytes. Gaps, resets and identity changes affect coverage. Offline dates use YYYY-MM-DD with inclusive custom dates. Crossing intervals are excluded. Search filters totals and CSV/XLSX exports.

Backup and transfer
Check integrity and space. Apply destination and schedule. Automatic backups run only while open. Automatic and safety copies are plaintext. Transfer an encrypted manual HSM and keep its unrecoverable password separately. Verify source and timestamp before confirming replacement. Restore creates a local safety copy, replaces history and requires new credentials and a fresh baseline. Images are limited to 63 GiB. Optimization may not reduce size.""",
)
