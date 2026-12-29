ERRORS = {
    "clock": ("ساعت سیستم پیش نرفت", "System clock did not advance"),
    "stale": (
        "هویت روتر تغییر کرد. دوباره متصل شوید.",
        "Router identity changed. Reconnect.",
    ),
    "permission": ("مجوز خواندن کافی نیست", "Read permission denied"),
    "auth": ("ورود رد شد", "Authentication rejected"),
    "tls": ("اعتبار TLS تأیید نشد", "TLS verification failed"),
    "response": ("پاسخ ناقص یا ناسازگار", "Incomplete or unsupported response"),
    "timeout": ("مهلت دریافت تمام شد", "Request timed out"),
    "network": ("ارتباط قطع شد", "Connection lost"),
    "busy_router": ("روتر مشغول است", "Router busy"),
}

ERRORS.update(
    {
        "refused": (
            "اتصال رد شد. پورت و فعال بودن سرویس را بررسی کنید.",
            "Connection refused. Check service and port.",
        ),
        "protocol": (
            "پروتکل ناسازگار است. سرویس و پورت را بررسی کنید.",
            "Wrong protocol. Check service and port.",
        ),
        "trust": (
            "گواهی مورد اعتماد نیست. مرجع معتبر را انتخاب کنید.",
            "Untrusted certificate. Select a verified CA.",
        ),
        "expired": (
            "گواهی منقضی شده است. ساعت و اعتبار را بررسی کنید.",
            "Expired certificate. Check clock and validity.",
        ),
        "mismatch": (
            "نام یا IP با گواهی همخوان نیست.",
            "Certificate name or IP mismatch.",
        ),
        "handshake": (
            "مذاکرهٔ TLS ناموفق بود. گواهی سرویس را بررسی کنید. TLS ناشناس پذیرفته نیست.",
            "TLS handshake failed. Check service certificate. Anonymous TLS is rejected.",
        ),
        "terminated": (
            "ارتباط به‌طور غیرمنتظره بسته شد.",
            "Unexpected connection termination.",
        ),
        "cancel": ("لغو شد", "Cancelled"),
        "consent": (
            "تأیید ارتباط بدون رمزنگاری لازم است.",
            "Plaintext API requires confirmation.",
        ),
        "tcp": ("TCP در دسترس، نوع سرویس نامعلوم", "TCP reachable, service unknown"),
        "tls_ok": ("TLS معتبر، نوع سرویس نامعلوم", "TLS verified, service unknown"),
        "diagnosed": ("نتیجهٔ بررسی در جزئیات اتصال", "See connection details"),
        "reconnecting": ("در حال اتصال مجدد…", "Reconnecting…"),
        "busy": ("در حال اتصال…", "Connecting…"),
        "rejected": (
            "درخواست رد شد. سرویس یا مجوز را بررسی کنید.",
            "Request rejected. Check permissions or service.",
        ),
        "network": (
            "روتر در دسترس نیست. نشانی، مسیر و شبکه را بررسی کنید.",
            "Router unreachable. Check address and route.",
        ),
    }
)
