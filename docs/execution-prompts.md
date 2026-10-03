# پرامپت‌های اجرایی فازهای توسعه MikroTik HotSpot Manager

## قواعد مشترک همه فازها

این پروژه فقط شامل **Dashboard** و **Users** است و از فناوری‌های زیر استفاده می‌کند:

- Backend: FastAPI، SQLAlchemy، SQLite، APScheduler
- Frontend: Next.js، React، Tailwind CSS، Recharts
- Router integration: MikroTik RouterOS REST API

### ساختار مرجع

اگر ساختار فعلی مخزن متفاوت است، ابتدا آن را بررسی کن و نام فایل‌ها را با ساختار موجود تطبیق بده؛ ساختار موازی یا تکراری نساز.

```text
backend/
  app/
    api/
    core/
    db/
    models/
    repositories/
    schemas/
    services/
    main.py
  tests/
frontend/
  app/
    dashboard/
    users/
  components/
  lib/
  tests/
.env.example
.gitignore
Makefile
README.md
```

### قانون سخت‌گیرانه TDD

برای هر تغییر رفتاری در کد، چرخه زیر الزامی است:

1. **RED:** فقط یک تست رفتاری کوچک بنویس.
2. همان تست را اجرا کن و مطمئن شو به‌دلیل نبود قابلیت موردنظر شکست می‌خورد، نه خطای syntax یا setup.
3. **GREEN:** کمترین کد لازم برای عبور تست را بنویس.
4. تست هدف و سپس کل suite را اجرا کن.
5. **REFACTOR:** فقط در حالت سبز، کد را تمیز کن.
6. قابلیت بعدی را با چرخه مستقل بعدی پیاده‌سازی کن.

نوشتن انبوه تست‌ها و سپس پیاده‌سازی ممنوع است. تستی که در اولین اجرا سبز باشد، مدرک TDD نیست و باید اصلاح شود.

### الزامات امنیتی مشترک

- هیچ رمز، token، session ID یا اطلاعات اتصال RouterOS در frontend، log، fixture، commit یا پاسخ API قرار نگیرد.
- تنظیمات حساس فقط از environment variables یا secret manager خوانده شوند.
- پیام خطا نباید URL دارای credential یا محتوای کامل پاسخ حساس روتر را افشا کند.
- عملیات router باید timeout محدود، مدیریت خطای صریح و TLS قابل پیکربندی داشته باشند.
- حالت پیش‌فرض عملیات خطرناک باید fail-closed باشد.
- توپولوژی، interface، subnet، gateway، pool و bridge هرگز حدس زده نشوند.

---

## فاز ۰ — راه‌اندازی پروژه و Health Check

### دامنه

اسکلت قابل‌اجرا برای backend و frontend ایجاد کن:

- FastAPI با endpoint سلامت
- SQLAlchemy و SQLite با session management
- پیکربندی مبتنی بر environment
- Next.js با دو مسیر خالی `Dashboard` و `Users`
- ابزارهای تست، lint و build
- health check ساده frontend به backend

### فایل‌های لازم

```text
backend/app/main.py
backend/app/api/health.py
backend/app/core/config.py
backend/app/db/base.py
backend/app/db/session.py
backend/tests/test_health.py
backend/pyproject.toml
frontend/app/layout.tsx
frontend/app/page.tsx
frontend/app/dashboard/page.tsx
frontend/app/users/page.tsx
frontend/lib/api.ts
frontend/tests/navigation.test.tsx
frontend/package.json
.env.example
.gitignore
Makefile
README.md
```

### workflow اجباری

- ابتدا تست `GET /api/health` را بنویس و شکست آن را مشاهده کن.
- سپس کمترین پیاده‌سازی برای پاسخ `200` و payload پایدار را اضافه کن.
- تست navigation برای وجود فقط دو مقصد Dashboard و Users را پیش از پیاده‌سازی UI بنویس.
- وابستگی پایگاه داده و app factory را طوری طراحی کن که در تست قابل override باشند.

### معیارهای پذیرش

- `GET /api/health` پاسخ `200` با ساختار زیر بدهد:

```json
{"status":"ok"}
```

- backend بدون نیاز به روتر واقعی اجرا شود.
- مسیرهای `/dashboard` و `/users` render شوند.
- فایل `.env.example` فقط placeholder داشته باشد.
- SQLite runtime و فایل‌های `.env` توسط Git نادیده گرفته شوند.
- lint، test و build از طریق دستورات مستند قابل اجرا باشند.

### دستورات راستی‌آزمایی

```bash
cd backend
python -m pytest tests/test_health.py -v
python -m pytest tests -q

cd ../frontend
npm test -- --run
npm run lint
npm run build

cd ..
git grep -nE 'password|token|secret' -- ':!*.example' ':!package-lock.json'
```

### غیرهدف‌ها

- اتصال واقعی به MikroTik
- authentication
- مدل User
- نمودار، scheduler یا داده زنده
- Docker و استقرار production

---

## فاز ۱ — آماده‌سازی واقعی MikroTik HotSpot

### دامنه

روتر واقعی را برای HotSpot، DHCP، DNS، NAT و captive portal آماده کن. این فاز زیرساختی است و نباید CRUD کاربران برنامه را پیاده‌سازی کند.

### فایل‌های لازم

```text
docs/router/discovery.md
docs/router/backup-and-rollback.md
docs/router/hotspot-plan.md
scripts/router/read-only-discovery.rsc
scripts/router/apply-hotspot.rsc
scripts/router/verify-hotspot.rsc
scripts/router/rollback-hotspot.rsc
```

### workflow و ایمنی اجباری

1. ابتدا فقط discovery خواندنی انجام بده و خروجی sanitized را مستند کن:
   - نسخه RouterOS
   - interfaceها و bridgeها
   - IP addressها و routeها
   - DHCP server/network
   - DNS settings
   - NAT rules
   - HotSpot server/profile موجود
2. interface، subnet، gateway، pool و uplink را حدس نزن.
3. قبل از هر تغییر:
   - export متنی و backup باینری تهیه کن؛
   - نام و محل backup را ثبت کن؛
   - روش rollback را آماده کن؛
   - Safe Mode را فعال کن.
4. script اعمال باید idempotent باشد یا قبل از ایجاد هر resource وجود آن را بررسی کند.
5. ruleها را با comment یکتا مثل `managed-by=hotspot-manager` علامت‌گذاری کن.
6. ruleهای موجود را حذف یا reorder نکن مگر با تأیید صریح.
7. تنظیمات management access، WAN، firewall پایه و default route را تغییر نده.
8. ابتدا در maintenance window یا محیط آزمایشی اجرا کن.
9. credentialها را داخل فایل‌های `.rsc` قرار نده.

### معیارهای پذیرش

- backup و مسیر rollback پیش از apply مستند شده باشند.
- کلاینت آزمایشی از DHCP، IP معتبر دریافت کند.
- DNS از شبکه HotSpot کار کند.
- NAT فقط برای subnet تأییدشده HotSpot اعمال شود.
- کاربر unauthenticated به captive portal هدایت شود.
- کاربر آزمایشی پس از login به اینترنت دسترسی داشته باشد.
- management access روتر و شبکه‌های خارج از scope قطع نشوند.
- script verification فقط وضعیت را بخواند و exit criteria روشن داشته باشد.

### دستورات راستی‌آزمایی

دستورات را فقط پس از جایگزینی مقادیر تأییدشده اجرا کن:

```bash
ssh "$ROUTER_USER@$ROUTER_HOST" '/system/resource/print'
ssh "$ROUTER_USER@$ROUTER_HOST" '/ip/hotspot/print detail'
ssh "$ROUTER_USER@$ROUTER_HOST" '/ip/dhcp-server/print detail'
ssh "$ROUTER_USER@$ROUTER_HOST" '/ip/dns/print'
ssh "$ROUTER_USER@$ROUTER_HOST" '/ip/firewall/nat/print detail'
```

روی کلاینت آزمایشی:

```bash
ipconfig getifaddr en0
nslookup example.com
curl -I http://example.com
```

### غیرهدف‌ها

- تغییر توپولوژی شبکه
- جایگزینی firewall
- VLAN redesign
- multi-router
- RADIUS یا User Manager
- مدیریت کاربران از FastAPI

---

## فاز ۲ — سرویس REST برای کاربران و sessionهای MikroTik

### دامنه

لایه اتصال امن به RouterOS REST API و APIهای backend زیر را ایجاد کن:

- ایجاد کاربر HotSpot
- خواندن فهرست و جزئیات کاربران
- ویرایش کاربر
- حذف کاربر
- فهرست sessionهای active
- disconnect کردن session
- خواندن counters مصرف از روتر

### فایل‌های لازم

```text
backend/app/core/config.py
backend/app/services/mikrotik/client.py
backend/app/services/mikrotik/exceptions.py
backend/app/services/mikrotik/users.py
backend/app/schemas/router_user.py
backend/app/api/router_users.py
backend/app/api/router_sessions.py
backend/tests/services/mikrotik/test_client.py
backend/tests/services/mikrotik/test_users.py
backend/tests/api/test_router_users.py
backend/tests/api/test_router_sessions.py
```

### workflow اجباری

برای هر endpoint یک tracer bullet مستقل اجرا کن:

1. تست ورودی، mapping و پاسخ را قبل از کد بنویس.
2. RouterOS را پشت interface یا transport قابل‌جایگزینی قرار بده.
3. ابتدا behavior سرویس را با fake transport تست کن.
4. سپس تست API را با dependency override اضافه کن.
5. تست‌های خطای timeout، authentication، not-found و malformed response را جداگانه RED→GREEN کن.
6. فقط integration testهای علامت‌گذاری‌شده اجازه اتصال به روتر واقعی دارند.

### ایمنی روتر

- تست‌های عادی هرگز به روتر واقعی متصل نشوند.
- عملیات mutating فقط روی HotSpot user و active session تأییدشده انجام شوند.
- قبل از `DELETE` و disconnect، شناسه resource را از روتر دوباره resolve کن.
- حذف یا disconnect با wildcard، query خالی یا شناسه مبهم ممنوع است.
- TLS verification پیش‌فرض فعال باشد.
- استفاده از HTTP ناامن فقط با flag صریح توسعه و هشدار واضح مجاز است.
- log شامل Authorization header، password یا response خام حساس نباشد.

### معیارهای پذیرش

- client دارای timeout و exception mapping پایدار باشد.
- API credential روتر را برنگرداند.
- ایجاد، خواندن، ویرایش و حذف کاربر تست رفتاری داشته باشند.
- active sessions قابل فهرست‌شدن و disconnect باشند.
- counters ورودی/خروجی به integer معتبر normalize شوند.
- خطاهای RouterOS به status code کنترل‌شده مانند `404`، `409` و `502` نگاشت شوند.
- endpoint حذف و disconnect در برابر شناسه خالی یا ناشناخته fail-closed باشند.

### دستورات راستی‌آزمایی

```bash
cd backend

python -m pytest tests/services/mikrotik/test_client.py -v
python -m pytest tests/services/mikrotik/test_users.py -v
python -m pytest tests/api/test_router_users.py -v
python -m pytest tests/api/test_router_sessions.py -v
python -m pytest tests -q

# فقط با روتر آزمایشی و opt-in صریح
RUN_ROUTER_INTEGRATION=1 \
python -m pytest -m router_integration -v
```

### غیرهدف‌ها

- ذخیره کاربران در DB محلی
- UI کاربران
- traffic limit
- device limit
- scheduler
- تغییر DHCP، DNS، NAT یا HotSpot server

---

## فاز ۳ — مدل محلی Users و صفحه مدیریت کاربران

### دامنه

مدل محلی User، repository/service و صفحه `/users` را پیاده‌سازی کن. عملیات create/update/delete باید DB محلی و RouterOS را با نتیجه مشخص هماهنگ کند.

### فایل‌های لازم

```text
backend/app/models/user.py
backend/app/schemas/user.py
backend/app/repositories/users.py
backend/app/services/users.py
backend/app/api/users.py
backend/app/db/migrations.py
backend/tests/models/test_user.py
backend/tests/repositories/test_users.py
backend/tests/services/test_users.py
backend/tests/api/test_users.py
frontend/app/users/page.tsx
frontend/components/users/UserTable.tsx
frontend/components/users/UserForm.tsx
frontend/components/users/DeleteUserDialog.tsx
frontend/lib/users-api.ts
frontend/tests/users-page.test.tsx
```

### workflow اجباری

- schema و constraintهای User را با تست DB شروع کن.
- هر عملیات create/list/update/delete را در یک چرخه مستقل توسعه بده.
- failure روتر و failure DB را قبل از پیاده‌سازی behavior جبرانی تست کن.
- تست frontend ابتدا وضعیت loading، success، empty و error را مشخص کند.
- تست component باید رفتار کاربر را بسنجد، نه جزئیات implementation.
- password فقط write-only باشد و هرگز در response، state پایدار یا local storage ذخیره نشود.

### معیارهای پذیرش

- User حداقل دارای `id`، `username`، `display_name`، `is_enabled`، timestamps و شناسه RouterOS باشد.
- username در DB یکتا و validate شده باشد.
- پاسخ API فاقد password باشد.
- صفحه Users دارای list، create، edit، enable/disable و delete باشد.
- وضعیت empty، loading و خطای قابل‌فهم نمایش داده شود.
- failure جزئی DB/Router باعث رکورد ظاهراً موفق نشود.
- اگر atomic transaction واقعی ممکن نیست، وضعیت synchronization و خطای قابل‌بازیابی ثبت شود.
- refresh صفحه اطلاعات را از backend دوباره دریافت کند.

### دستورات راستی‌آزمایی

```bash
cd backend
python -m pytest tests/models/test_user.py -v
python -m pytest tests/repositories/test_users.py -v
python -m pytest tests/services/test_users.py -v
python -m pytest tests/api/test_users.py -v
python -m pytest tests -q

cd ../frontend
npm test -- --run tests/users-page.test.tsx
npm test -- --run
npm run lint
npm run build
```

### غیرهدف‌ها

- نقش‌ها و permissionهای پیچیده
- ثبت password در DB
- import گروهی
- voucher
- billing یا payment
- SMS، Telegram یا email workflow
- RADIUS و User Manager

---

## فاز ۴ — محدودیت کل ترافیک با `limit-bytes-total`

### دامنه

برای هر User امکان تعیین سقف کل مصرف داده را فراهم کن و آن را به `limit-bytes-total` در RouterOS نگاشت کن.

### فایل‌های لازم

```text
backend/app/models/user.py
backend/app/schemas/user.py
backend/app/services/traffic_limits.py
backend/app/services/mikrotik/users.py
backend/app/api/users.py
backend/tests/services/test_traffic_limits.py
backend/tests/api/test_user_traffic_limit.py
frontend/components/users/TrafficLimitField.tsx
frontend/components/users/UserForm.tsx
frontend/tests/traffic-limit.test.tsx
```

### workflow اجباری

- ابتدا تست تبدیل واحدهای UI به bytes را بنویس.
- boundaryهای صفر، null، منفی، overflow و مقدار بسیار بزرگ را جداگانه تست کن.
- تست mapping به property دقیق `limit-bytes-total` قبل از تغییر RouterOS نوشته شود.
- تست کن که `null` به‌معنای بدون محدودیت است؛ semantics مقدار صفر را حدس نزن و مطابق RouterOS تأیید کن.
- تست failure روتر باید تضمین کند UI یا DB موفقیت کاذب نشان نمی‌دهد.

### ایمنی روتر

- فقط property همان کاربر هدف تغییر کند.
- تغییر profile، queue، firewall یا سایر کاربران ممنوع است.
- قبل و بعد از update مقدار limit کاربر دوباره خوانده شود.
- unit conversion باید integer، deterministic و بدون floating-point rounding مبهم باشد.
- ابتدا روی کاربر آزمایشی غیرتولیدی verify شود.

### معیارهای پذیرش

- API یک مقدار canonical بر حسب byte دریافت و برگرداند.
- UI امکان انتخاب واحد خوانا مثل MB/GB داشته باشد.
- مقدار ذخیره‌شده DB و مقدار RouterOS پس از update برابر باشند.
- حذف limit رفتار مستند و تست‌شده داشته باشد.
- مقدار نامعتبر قبل از تماس با RouterOS با `422` رد شود.
- کاربر آزمایشی پس از عبور از سقف مطابق رفتار RouterOS محدود شود.

### دستورات راستی‌آزمایی

```bash
cd backend
python -m pytest tests/services/test_traffic_limits.py -v
python -m pytest tests/api/test_user_traffic_limit.py -v
python -m pytest tests -q

cd ../frontend
npm test -- --run tests/traffic-limit.test.tsx
npm test -- --run
npm run lint
npm run build

# فقط روی کاربر آزمایشی
curl -fsS \
  -H "Authorization: Bearer $APP_TOKEN" \
  "$APP_URL/api/users/$TEST_USER_ID"
```

### غیرهدف‌ها

- rate limiting بر حسب Mbps
- Simple Queue یا Queue Tree
- بسته‌های زمانی
- خرید حجم
- تمدید خودکار
- billing

---

## فاز ۵ — محدودیت تعداد دستگاه با profileهای `shared-users`

### دامنه

محدودیت تعداد session هم‌زمان هر کاربر را با HotSpot user profile و property `shared-users` اعمال کن.

### فایل‌های لازم

```text
backend/app/models/user.py
backend/app/models/router_profile.py
backend/app/schemas/user.py
backend/app/services/device_limits.py
backend/app/services/mikrotik/profiles.py
backend/app/api/users.py
backend/tests/services/test_device_limits.py
backend/tests/services/mikrotik/test_profiles.py
backend/tests/api/test_user_device_limit.py
frontend/components/users/DeviceLimitField.tsx
frontend/components/users/UserForm.tsx
frontend/tests/device-limit.test.tsx
```

### workflow اجباری

- ابتدا behavior برای limitهای `1`، چنددستگاهی، نامعتبر و بدون limit را تست کن.
- الگوریتم نام‌گذاری profileهای مدیریت‌شده را قبل از پیاده‌سازی تست کن.
- reuse کردن profile موجود با همان `shared-users` و جلوگیری از duplicate را تست کن.
- تغییر profile کاربر و cleanup profile بلااستفاده را در چرخه‌های جدا پیاده‌سازی کن.
- race condition ایجاد profile را با constraint یا handling صریح پوشش بده.

### ایمنی روتر

- profileهای دستی موجود را تغییر یا حذف نکن.
- فقط profileهایی که comment یا prefix مالکیت برنامه دارند مدیریت شوند.
- نام profile باید deterministic و دارای namespace مانند `hm-shared-<N>` باشد.
- قبل از حذف profile، نبود هیچ user وابسته دوباره بررسی شود.
- مقدار `shared-users` باید در بازه امن و پیکربندی‌شده باشد.
- MAC binding، IP binding یا device fingerprinting اضافه نکن.

### معیارهای پذیرش

- مقدار device limit در DB و UI قابل تنظیم باشد.
- profile مناسب ایجاد یا reuse شود.
- چند کاربر با limit یکسان از profile مدیریت‌شده مشترک استفاده کنند.
- profileهای غیرمتعلق به برنامه دست‌نخورده بمانند.
- cleanup تنها برای profile مدیریت‌شده و بدون reference انجام شود.
- تلاش برای session بیشتر از limit با رفتار واقعی RouterOS راستی‌آزمایی شود.
- API برای مقادیر خارج از بازه `422` بدهد.

### دستورات راستی‌آزمایی

```bash
cd backend
python -m pytest tests/services/test_device_limits.py -v
python -m pytest tests/services/mikrotik/test_profiles.py -v
python -m pytest tests/api/test_user_device_limit.py -v
python -m pytest tests -q

cd ../frontend
npm test -- --run tests/device-limit.test.tsx
npm test -- --run
npm run lint
npm run build

# بررسی خواندنی روی روتر آزمایشی
ssh "$ROUTER_USER@$ROUTER_HOST" \
  '/ip/hotspot/user/profile/print detail where comment~"managed-by=hotspot-manager"'
```

### غیرهدف‌ها

- شناسایی فیزیکی دستگاه
- MAC allowlist
- جلوگیری تضمینی از credential sharing
- profileهای سرعت یا زمان
- RADIUS و User Manager

---

## فاز ۶ — Dashboard با داده نزدیک به بلادرنگ

### دامنه

Dashboard را با داده‌های واقعی backend بساز:

- سلامت روتر
- تعداد کل و فعال کاربران
- تعداد sessionهای فعال
- مجموع مصرف گزارش‌شده
- جدول sessionهای فعال
- refresh دوره‌ای و دستی

### فایل‌های لازم

```text
backend/app/schemas/dashboard.py
backend/app/services/dashboard.py
backend/app/api/dashboard.py
backend/tests/services/test_dashboard.py
backend/tests/api/test_dashboard.py
frontend/app/dashboard/page.tsx
frontend/components/dashboard/StatCard.tsx
frontend/components/dashboard/ActiveSessionsTable.tsx
frontend/components/dashboard/RouterStatus.tsx
frontend/lib/dashboard-api.ts
frontend/tests/dashboard.test.tsx
```

### workflow اجباری

- contract پاسخ dashboard را ابتدا با تست API تثبیت کن.
- aggregationها را با داده خالی، عادی و ناسازگار تست کن.
- timeout روتر باید dashboard را به خطای کنترل‌شده یا وضعیت degraded ببرد.
- frontend را با تست‌های loading، empty، success، partial failure و refresh بساز.
- polling باید با fake timers تست شود و هنگام unmount متوقف شود.

### ایمنی روتر

- Dashboard فقط عملیات خواندنی انجام دهد.
- interval polling قابل تنظیم باشد و مقدار پیش‌فرض فشار غیرضروری به روتر وارد نکند.
- درخواست‌های overlap شده cancel یا deduplicate شوند.
- failure روتر باعث retry loop سریع و نامحدود نشود.
- backoff و timeout محدود داشته باشد.

### معیارهای پذیرش

- dashboard هیچ داده ساختگی در runtime نمایش ندهد.
- زمان آخرین refresh مشخص باشد.
- وضعیت offline/degraded از صفر واقعی متمایز باشد.
- refresh دستی قابل استفاده باشد.
- polling در background یا پس از unmount leak ایجاد نکند.
- table sessionها username، IP، MAC، uptime و counters موجود را نشان دهد.
- هیچ credential یا پاسخ خام RouterOS به browser نرسد.

### دستورات راستی‌آزمایی

```bash
cd backend
python -m pytest tests/services/test_dashboard.py -v
python -m pytest tests/api/test_dashboard.py -v
python -m pytest tests -q

cd ../frontend
npm test -- --run tests/dashboard.test.tsx
npm test -- --run
npm run lint
npm run build

curl -fsS \
  -H "Authorization: Bearer $APP_TOKEN" \
  "$APP_URL/api/dashboard"
```

### غیرهدف‌ها

- WebSocket
- نمودار تاریخی
- analytics پیچیده
- alerting
- multi-router
- تغییر وضعیت router از Dashboard

---

## فاز ۷ — نمونه‌برداری مصرف و نمودارهای تاریخی

### دامنه

مدل `usage_samples`، job دوره‌ای APScheduler، API history و نمودارهای Recharts را اضافه کن.

### فایل‌های لازم

```text
backend/app/models/usage_sample.py
backend/app/repositories/usage_samples.py
backend/app/services/usage_collector.py
backend/app/services/scheduler.py
backend/app/api/usage.py
backend/tests/repositories/test_usage_samples.py
backend/tests/services/test_usage_collector.py
backend/tests/services/test_scheduler.py
backend/tests/api/test_usage.py
frontend/components/dashboard/UsageChart.tsx
frontend/lib/usage-api.ts
frontend/tests/usage-chart.test.tsx
```

### workflow اجباری

- ابتدا persistence یک sample را تست کن.
- collector را با snapshot روتر fake و ساعت قابل تزریق توسعه بده.
- duplicate execution، restart scheduler و failure روتر را جداگانه تست کن.
- aggregation بازه زمانی را قبل از نمودار پیاده‌سازی و تست کن.
- timezone، ترتیب timestamps و gapهای داده را در تست پوشش بده.
- تست frontend باید داده خالی، gap، tooltip و responsive rendering را بررسی کند.

### ایمنی روتر و scheduler

- collector فقط endpointهای خواندنی RouterOS را فراخوانی کند.
- scheduler در test environment و workerهای تکراری به‌طور خودکار start نشود.
- فقط یک scheduler فعال باشد یا job دارای lock/idempotency باشد.
- job دارای `max_instances=1`، timeout و coalescing مناسب باشد.
- failure یک cycle نباید sample جعلی صفر تولید کند.
- interval از config خوانده شود و حداقل امن داشته باشد.

### معیارهای پذیرش

- هر sample شامل timestamp، user reference و counters خام لازم باشد.
- sampleها با timestamp UTC ذخیره شوند.
- API history بازه زمانی محدود و validate‌شده بپذیرد.
- chart از داده واقعی API استفاده کند.
- نبود sample با «بدون داده» نمایش داده شود، نه مصرف صفر.
- اجرای هم‌زمان job رکورد تکراری غیرقابل‌تشخیص نسازد.
- restart برنامه scheduler duplicate ایجاد نکند.

### دستورات راستی‌آزمایی

```bash
cd backend
python -m pytest tests/repositories/test_usage_samples.py -v
python -m pytest tests/services/test_usage_collector.py -v
python -m pytest tests/services/test_scheduler.py -v
python -m pytest tests/api/test_usage.py -v
python -m pytest tests -q

cd ../frontend
npm test -- --run tests/usage-chart.test.tsx
npm test -- --run
npm run lint
npm run build

curl -fsS \
  -H "Authorization: Bearer $APP_TOKEN" \
  "$APP_URL/api/usage?from=$FROM_ISO&to=$TO_ISO"
```

### غیرهدف‌ها

- data warehouse
- forecasting
- anomaly detection
- گزارش مالی
- exportهای پیچیده
- Prometheus/Grafana اجباری

---

## فاز ۸ — Reset کردن counters با حفظ تاریخچه

### دامنه

عملیات reset counters برای یک User را اضافه کن، به‌گونه‌ای که تاریخچه مصرف از بین نرود و reset به‌صورت audit record ثبت شود.

### فایل‌های لازم

```text
backend/app/models/usage_reset.py
backend/app/repositories/usage_resets.py
backend/app/services/usage_reset.py
backend/app/services/mikrotik/users.py
backend/app/api/users.py
backend/tests/services/test_usage_reset.py
backend/tests/api/test_usage_reset.py
frontend/components/users/ResetCountersDialog.tsx
frontend/tests/reset-counters.test.tsx
```

### workflow اجباری

ترتیب رفتار را با تست end-to-end سرویس تثبیت کن:

1. snapshot قبل از reset خوانده شود.
2. snapshot در DB ذخیره شود.
3. فرمان reset فقط برای User هدف اجرا شود.
4. counters پس از reset دوباره خوانده شوند.
5. audit record نتیجه را ثبت کند.
6. نمودار تاریخی با baseline/reset boundary درست محاسبه شود.

برای failure در هر مرحله تست مستقل بنویس. retry نباید مصرف تاریخی را دو بار محاسبه کند.

### ایمنی روتر

- reset گروهی، wildcard و reset همه کاربران ممنوع است.
- User محلی باید به شناسه دقیق RouterOS resolve شود.
- قبل از عملیات، username و RouterOS ID دوباره خوانده و تطبیق داده شوند.
- UI نیازمند confirmation صریح با نمایش نام کاربر باشد.
- endpoint باید در برابر double-click یا retry idempotent باشد.
- حذف history محلی در این عملیات ممنوع است.
- reset session یا disconnect فقط در صورت الزام مستند RouterOS و با تأیید جدا انجام شود.

### معیارهای پذیرش

- reset فقط روی یک User مشخص انجام شود.
- sample قبل از reset حفظ شود.
- audit شامل زمان، User، counters قبل/بعد و وضعیت عملیات باشد؛ credential ثبت نشود.
- نمودار پس از reset از صفر شدن counter دچار مقدار منفی نشود.
- failure روتر به‌عنوان reset موفق ثبت نشود.
- retry با idempotency key عملیات را دوباره اجرا نکند.
- UI هشدار برگشت‌ناپذیری counter روتر را نمایش دهد.

### دستورات راستی‌آزمایی

```bash
cd backend
python -m pytest tests/services/test_usage_reset.py -v
python -m pytest tests/api/test_usage_reset.py -v
python -m pytest tests -q

cd ../frontend
npm test -- --run tests/reset-counters.test.tsx
npm test -- --run
npm run lint
npm run build

# فقط برای کاربر آزمایشی و با idempotency key یکتا
curl -fsS -X POST \
  -H "Authorization: Bearer $APP_TOKEN" \
  -H "Idempotency-Key: $RESET_REQUEST_ID" \
  "$APP_URL/api/users/$TEST_USER_ID/reset-counters"
```

### غیرهدف‌ها

- حذف usage history
- reset همه کاربران
- زمان‌بندی reset ماهانه
- billing cycle
- refund یا محاسبات مالی
- reset تنظیمات روتر

---

## فاز ۹ — نهایی‌سازی UI و تجربه کاربری

### دامنه

ظاهر و تعامل دو صفحه Dashboard و Users را نهایی کن:

- layout و navigation
- responsive design
- loading skeleton
- empty/error states
- confirmation dialog
- toast یا feedback قابل‌دسترسی
- فرمت یکسان حجم، زمان و تاریخ
- accessibility پایه

### فایل‌های لازم

```text
frontend/app/layout.tsx
frontend/app/globals.css
frontend/app/dashboard/page.tsx
frontend/app/users/page.tsx
frontend/components/layout/AppShell.tsx
frontend/components/ui/LoadingState.tsx
frontend/components/ui/EmptyState.tsx
frontend/components/ui/ErrorState.tsx
frontend/components/ui/ConfirmDialog.tsx
frontend/lib/formatters.ts
frontend/tests/layout.test.tsx
frontend/tests/accessibility.test.tsx
frontend/tests/formatters.test.ts
```

### workflow اجباری

- هر تغییر interaction با تست failing شروع شود.
- formatterهای bytes، duration و datetime ابتدا unit test داشته باشند.
- keyboard navigation و accessible name برای dialog و actionها تست شوند.
- responsive behavior حداقل در viewportهای mobile و desktop بررسی شود.
- selector تست‌ها بر اساس role و accessible name باشد، نه classهای Tailwind.
- refactor componentها فقط پس از سبز بودن suite انجام شود.

### معیارهای پذیرش

- فقط Dashboard و Users در navigation اصلی باشند.
- صفحات در mobile و desktop بدون overflow ناخواسته قابل استفاده باشند.
- loading، empty، error و degraded state از هم متمایز باشند.
- عملیات خطرناک confirmation داشته باشند.
- focus dialog مدیریت و پس از بستن برگردانده شود.
- رنگ تنها ابزار انتقال وضعیت نباشد.
- حجم، زمان و تاریخ در کل UI یکسان نمایش داده شوند.
- build production بدون error انجام شود.

### دستورات راستی‌آزمایی

```bash
cd frontend
npm test -- --run tests/layout.test.tsx
npm test -- --run tests/accessibility.test.tsx
npm test -- --run tests/formatters.test.ts
npm test -- --run
npm run lint
npm run build
```

راستی‌آزمایی دستی محدود:

```text
- عرض 375px: Users و Dashboard
- عرض 1440px: Users و Dashboard
- navigation کامل فقط با keyboard
- create/edit/delete/reset با screen-reader labels
- شبیه‌سازی backend offline و router degraded
```

### غیرهدف‌ها

- افزودن صفحه جدید
- dark mode مگر از قبل موجود باشد
- animation پیچیده
- design system مستقل
- localization چندزبانه
- analytics یا tracking کاربر

---

## فاز ۱۰ — امنیت و آماده‌سازی Production

### دامنه

پروژه را برای استقرار production سخت‌سازی کن:

- authentication ساده و امن برای پنل
- authorization یک‌سطحی
- CORS محدود
- security headers
- secret management
- log redaction
- validation و rate limiting عملیات حساس
- backup پایگاه داده
- health/readiness
- تنظیم production server
- مستندات deployment و rollback

### فایل‌های لازم

```text
backend/app/core/security.py
backend/app/core/logging.py
backend/app/core/rate_limit.py
backend/app/api/auth.py
backend/app/api/health.py
backend/tests/security/test_auth.py
backend/tests/security/test_authorization.py
backend/tests/security/test_redaction.py
backend/tests/security/test_cors.py
frontend/middleware.ts
frontend/lib/auth.ts
frontend/tests/auth.test.tsx
deploy/backend.service
deploy/frontend.service
deploy/reverse-proxy.conf.example
scripts/backup-db.sh
scripts/restore-db.sh
docs/deployment.md
docs/security.md
docs/rollback.md
.env.production.example
```

### workflow اجباری

- ابتدا تست دسترسی unauthenticated به endpointهای محافظت‌شده را بنویس.
- سپس login، session expiry، logout و unauthorized behavior را مستقل RED→GREEN کن.
- تست redaction باید credential و Authorization header را در log input تزریق کند و نبود آن‌ها را در output تأیید کند.
- CORS، trusted hosts، request size و rate limit را با تست behavior پوشش بده.
- backup/restore را روی یک SQLite آزمایشی اجرا و صحت داده بازیابی‌شده را مقایسه کن.
- dependency audit و production build جزو verification نهایی باشند.

### ایمنی روتر و production

- حساب RouterOS با کمترین permission لازم ساخته شود؛ از حساب admin استفاده نشود.
- دسترسی RouterOS REST فقط از host یا subnet برنامه مجاز باشد.
- TLS verification فعال و certificate policy مستند باشد.
- credentialها فقط در environment محافظت‌شده یا secret store باشند.
- debug mode در production خاموش باشد.
- logها نباید password، cookie، token، Authorization header یا URL حساس داشته باشند.
- endpointهای delete، disconnect و reset دارای authentication، rate limit و audit باشند.
- پیش از استقرار، backup DB و backup/export روتر تهیه شود.
- rollback برنامه نباید schema یا history را بدون backup حذف کند.

### معیارهای پذیرش

- همه endpointها به‌جز health/login طبق policy محافظت شوند.
- frontend هیچ secret مربوط به روتر دریافت نکند.
- cookie یا token مطابق روش انتخاب‌شده دارای تنظیمات امن باشد.
- CORS فقط originهای مشخص production را بپذیرد.
- log redaction با تست خودکار ثابت شود.
- backup و restore واقعی روی DB آزمایشی موفق باشند.
- health و readiness از هم تفکیک شوند؛ قطع روتر readiness را مطابق policy نشان دهد.
- serverها با debug خاموش و config production اجرا شوند.
- dependency audit بررسی و یافته‌های باقی‌مانده مستند شوند.
- راهنمای deployment، rollback و incident recovery کامل باشد.

### دستورات راستی‌آزمایی

```bash
cd backend
python -m pytest tests/security -v
python -m pytest tests -q
python -m pip check

cd ../frontend
npm test -- --run tests/auth.test.tsx
npm test -- --run
npm run lint
npm run build
npm audit --omit=dev

cd ..
./scripts/backup-db.sh "$TEST_DATABASE_PATH" "$BACKUP_PATH"
./scripts/restore-db.sh "$BACKUP_PATH" "$RESTORED_DATABASE_PATH"

curl -i "$APP_URL/api/health"
curl -i "$APP_URL/api/readiness"

# باید بدون احراز هویت رد شود
curl -i "$APP_URL/api/users"

# بررسی فایل‌های track‌شده برای secret احتمالی
git grep -nEI \
  '(password|secret|token|authorization)[[:space:]]*[:=][[:space:]]*[^$<{"]+' \
  -- ':!*.example' ':!package-lock.json'
```

### غیرهدف‌ها

- نقش‌ها و RBAC پیچیده
- ثبت‌نام عمومی
- SSO/OAuth سازمانی مگر نیاز جداگانه اعلام شود
- high availability
- Kubernetes
- multi-router
- Billing، Payment، SMS، Telegram یا Voucher
- RADIUS یا User Manager
- analytics پیچیده

---

## تعریف نهایی Done

یک فاز فقط زمانی کامل تلقی می‌شود که:

- تمام معیارهای پذیرش همان فاز برآورده شده باشند.
- برای هر رفتار جدید، شکست RED پیش از production code مشاهده شده باشد.
- تست هدف، suite کامل، lint و build مرتبط سبز باشند.
- هیچ warning جدید و حل‌نشده‌ای باقی نمانده باشد.
- برای عملیات روتر، read-back پس از تغییر انجام شده باشد.
- backup و rollback موردنیاز پیش از تغییرات سخت‌افزاری آماده شده باشند.
- هیچ credential یا secret وارد frontend، log، repository یا پاسخ API نشده باشد.
- non-goalهای پروژه وارد implementation نشده باشند.
- README یا مستندات عملیاتی متناسب با تغییرات همان فاز به‌روز شده باشند.