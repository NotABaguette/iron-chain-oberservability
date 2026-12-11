# راهنمای بهره‌برداری سرور — پایش زنجیره سنگ آهن تا فولاد

این راهنما برای کسی است که سرور لینوکسی سامانه را نگه می‌دارد. جزئیات کامل‌تر (به انگلیسی) در `README.md`، بخش «Linux server» است.

مسیرها در این راهنما: برنامه در `/opt/orechain`، کاربر سرویس `orechain`.

سامانه دو سرویس دارد:

- `orechain-web`: وب‌سرور (فقط روی `127.0.0.1:8000`؛ کاربران از راه nginx و HTTPS وصل می‌شوند)
- `orechain-scheduler`: زمان‌بند جمع‌آوری داده (دلار، بورس کالا، کدال، نگاشت نام‌ها)

پشتیبان‌گیری روزانه هم با `orechain-backup.timer` انجام می‌شود.

## ۱. نصب از بسته (بدون اینترنت)

پیش‌نیاز: لینوکس x86_64 با glibc نسخه ۲٫۲۸ یا بالاتر و پایتون ۳٫۱۲، ۳٫۱۳ یا ۳٫۱۴. هر بسته برای یکی از این نسخه‌ها ساخته شده است (`py312`، `py313` یا `py314` در نام فایل): بسته‌ای را بردارید که با خروجی `python3 --version` روی سرور جور است.

```bash
python3 --version                                            # نسخهٔ پایتون سرور
sudo apt install python3 python3-venv nginx rsync unzip      # Ubuntu / Debian
# RHEL / Rocky / Alma 8 یا 9:  sudo dnf install python3.12 nginx rsync
```

فایل بسته (مثلاً `orechain-<نسخه>-py314-linux-x86_64.tar.gz`) و فایل `.sha256` آن را روی سرور بیاورید:

```bash
sha256sum -c orechain-<نسخه>-py314-linux-x86_64.tar.gz.sha256
sudo useradd --system --user-group --home-dir /opt/orechain --shell /usr/sbin/nologin orechain
sudo mkdir -p /opt/orechain
sudo tar -xzf orechain-<نسخه>-py314-linux-x86_64.tar.gz -C /opt/orechain --strip-components=1
sudo chown -R orechain:orechain /opt/orechain
cd /opt/orechain
sudo -u orechain scripts/linux/setup.sh
```

`setup.sh` بسته‌های پایتون را از پوشهٔ `wheels-linux` نصب می‌کند (اینترنت لازم نیست)، فایل `.env` را می‌سازد و پایگاه داده را آماده می‌کند. اجرای دوباره‌اش بی‌خطر است.

فایل `/opt/orechain/.env` را بازبینی کنید:

```
ORECHAIN_HOST=127.0.0.1
ORECHAIN_PORT=8000
ORECHAIN_DEV_NO_AUTH=0
ORECHAIN_COOKIE_SECURE=1      # فقط وقتی سایت از راه HTTPS باز می‌شود
```

نخستین کاربر (گذرواژه دو بار پرسیده می‌شود؛ نقش `editor` به صفحه‌های «مدیریت داده» دسترسی دارد، `viewer` فقط می‌بیند):

```bash
cd /opt/orechain/backend
sudo -u orechain .venv/bin/python -m orechain user add ali --role editor
```

کاربران بعدی را یک ویرایشگر از «مدیریت داده» ← «کاربران» می‌سازد.

سرویس‌ها:

```bash
sudo /opt/orechain/deploy/install-systemd.sh
```

HTTPS: فایل نمونهٔ `deploy/nginx-orechain.conf` را در nginx نصب کنید، `server_name` و مسیر گواهی را درست کنید و سپس:

```bash
sudo nginx -t && sudo systemctl reload nginx
sudo systemctl restart orechain-web
```

## ۲. روشن، خاموش، وضعیت

```bash
systemctl status orechain-web orechain-scheduler orechain-backup.timer
sudo systemctl restart orechain-web            # پس از تغییر .env
sudo systemctl stop orechain-web orechain-scheduler
sudo systemctl start orechain-web orechain-scheduler
journalctl -u orechain-web -n 100              # گزارش وب‌سرور
tail -n 100 /opt/orechain/data/logs/scheduler.log   # گزارش زمان‌بند
sudo -u orechain /opt/orechain/scripts/linux/run_scheduler.sh --status   # آخرین اجرا و نوبت بعدی هر کار
```

اجرای دستی یک کار جمع‌آوری (اول زمان‌بند را متوقف کنید، چون هر دو از یک قفل استفاده می‌کنند):

```bash
sudo systemctl stop orechain-scheduler
cd /opt/orechain && sudo -u orechain scripts/linux/run_scheduler.sh --job fx    # یا ime، codal، map
sudo systemctl start orechain-scheduler
```

## ۳. بازبینی روزانه (چند دقیقه)

1. **نوار تازگی داده** بالای هر صفحه: دلار، بورس کالا و کدال باید تازه باشند. روزهای تعطیل بورس، نبود معامله طبیعی است.
2. **«مدیریت داده» ← «اجرای جمع‌آورها»**: هر اجرا با وضعیت، تعداد ردیف و خطا. وضعیت `empty` در روز تعطیل طبیعی است؛ خطای تکراری را بررسی کنید (گزارش زمان‌بند).
3. **«صف نگاشت نام‌ها»**: نام‌های تازهٔ کالا که هیچ قاعده‌ای پیدا نکرده‌اند. برای هرکدام یک قاعده بسازید؛ روی داده‌های قبلی هم بلافاصله اعمال می‌شود.
4. پشتیبان دیشب ساخته شده باشد: `ls /opt/orechain/backups`

## ۴. کار دستی ماهانه («مدیریت داده»، نقش ویرایشگر)

| داده | صفحه | توضیح |
|---|---|---|
| تولید، واردات، صادرات و مصرف ملی | «آمار ملی» | از گزارش ماهانهٔ انجمن تولیدکنندگان فولاد (PDF). مقادیر **تجمعی** سال مالی. می‌توانید قالب اکسل را از همین صفحه بگیرید، پر کنید و بارگذاری کنید. ردیف‌ها پیش‌نویس‌اند تا تأیید شوند؛ فقط ردیف تأییدشده در «تولید و مصرف» دیده می‌شود. |
| تعرفهٔ گاز و برق | «تعرفه انرژی» | هر مقدار از ماه خودش تا مقدار بعدی معتبر است. با تغییر تعرفه، ردیف تازه وارد کنید. |
| قیمت بازار آزاد و جهانی، از جمله **قراضه** | «قیمت‌های دستی» | ورود دستی یا بارگذاری با قالب اکسل همین صفحه. ارز (IRR/USD) و مبنا (با/بی ارزش افزوده، محل تحویل) را ثبت کنید. |

نکته: حاشیهٔ سود مرحلهٔ فولادسازی (آهن اسفنجی ← شمش/اسلب) فقط وقتی دیده می‌شود که قیمت قراضه را در «قیمت‌های دستی» با منبع «بازار آزاد» وارد کنید. اگر بورس کالا ۱۲ ماه برای کالایی قیمتی نداشته باشد، قیمت از منبع دستی گرفته و با همین برچسب نشان داده می‌شود.

## ۵. قاعدهٔ توقف کدال

اگر کدال درخواست را رد کند یا کپچا نشان دهد، جمع‌آور کدال خودش متوقف می‌شود و **۲۴ ساعت** هیچ درخواستی به کدال نمی‌فرستد (وضعیت در `data/codal_state.json`). این توقف **عمداً هیچ راه دور زدنی ندارد**: آن را دستی پاک نکنید، فایل وضعیت را حذف نکنید و فاصلهٔ درخواست‌ها را کم نکنید. پس از ۲۴ ساعت زمان‌بند خودش ادامه می‌دهد. اگر رد شدن تکرار شد، به مالک سامانه خبر دهید.

همین اصل برای همهٔ منبع‌ها برقرار است: اگر منبعی دسترسی را بست، راه دور زدن نمی‌جوییم و خبر می‌دهیم.

## ۶. پشتیبان‌گیری و بازگردانی

پشتیبان هر شب ساعت ۰۲:۳۰ در `/opt/orechain/backups/<تاریخ-ساعت>/` ساخته می‌شود و ۱۴ نسخهٔ آخر نگه داشته می‌شود. پشتیبان دستی:

```bash
sudo systemctl start orechain-backup.service
```

هر پشتیبان شامل `app.db` (بررسی‌شده با integrity_check)، `manifest.json`، پوشهٔ `raw` و فایل‌های وضعیت است. پوشهٔ پشتیبان را مرتب به جای دیگری (دیسک یا سرور دیگر) کپی کنید. پشتیبانی که شکست بخورد با پسوند `-FAILED` می‌ماند.

بازگردانی:

```bash
sudo systemctl stop orechain-web orechain-scheduler
cd /opt/orechain
sudo -u orechain cp backups/<تاریخ-ساعت>/app.db data/app.db
sudo rm -f data/app.db-wal data/app.db-shm
sudo -u orechain cp -a backups/<تاریخ-ساعت>/raw/. data/raw/
sudo -u orechain backend/.venv/bin/python scripts/sqlite_backup.py --check data/app.db
(cd backend && sudo -u orechain .venv/bin/python -m orechain db init)
sudo systemctl start orechain-web orechain-scheduler
```

## ۷. به‌روزرسانی به بستهٔ تازه

پوشه‌های `data` و `backups` و فایل `.env` هرگز داخل بسته نیستند، پس با باز کردن بستهٔ تازه روی همان پوشه از بین نمی‌روند.

```bash
sudo systemctl stop orechain-web orechain-scheduler
sudo systemctl start orechain-backup.service
sha256sum -c orechain-<نسخه تازه>-py314-linux-x86_64.tar.gz.sha256
sudo tar -xzf orechain-<نسخه تازه>-py314-linux-x86_64.tar.gz -C /opt/orechain --strip-components=1
sudo chown -R orechain:orechain /opt/orechain
cd /opt/orechain && sudo -u orechain scripts/linux/setup.sh
sudo systemctl start orechain-web orechain-scheduler
```

اگر در یادداشت نسخه گفته شده که فایل‌های `deploy/systemd` تغییر کرده‌اند، پس از آن `sudo deploy/install-systemd.sh` را هم اجرا کنید.

هرگز پوشهٔ `data` سرور را در git ثبت نکنید؛ برای نگه‌داری آن فقط از پشتیبان استفاده کنید.

## ۸. تحلیل با Claude (MCP)

وب‌سرور در نشانی `/mcp` یک سرور MCP فقط‌خواندنی هم دارد. با آن Claude Code یا Claude Desktop روی رایانهٔ شما می‌تواند داده‌های سامانه را بخواند و تحلیل کند، ولی هیچ چیزی را تغییر نمی‌دهد. جدول‌های کاربران، گزارش رویدادها و توکن‌ها هم از دسترس آن بیرون‌اند. آنچه Claude می‌خواند در گفت‌وگو و در نتیجه به Anthropic فرستاده می‌شود.

ساختن توکن برای یک کاربر فعال (توکن فقط یک بار نشان داده می‌شود؛ مثل گذرواژه نگهش دارید):

```bash
cd /opt/orechain/backend && sudo -u orechain .venv/bin/python -m orechain token add kiarash --name claude-mac
```

فهرست توکن‌ها و باطل کردن یکی از آن‌ها:

```bash
cd /opt/orechain/backend && sudo -u orechain .venv/bin/python -m orechain token list
```

```bash
cd /opt/orechain/backend && sudo -u orechain .venv/bin/python -m orechain token revoke <شماره>
```

روی مک، در Claude Code (به‌جای `orc_...` توکن را بگذارید):

```bash
claude mcp add --scope user --transport http orechain https://price.steelnetwork.website/mcp --header "Authorization: Bearer orc_..."
```

با `claude mcp list` باید کنار `orechain` عبارت `Connected` دیده شود. اگر `401` دیدید، توکن اشتباه است یا باطل شده. برای Claude Desktop به بخش «Analysis with Claude (MCP)» در `README.md` نگاه کنید.

برای کار کردن این بخش، سرور باید به بسته‌ای به‌روز شود که آن را دارد (بخش ۷). اسکریپت `setup.sh` جدول توکن‌ها را خودش به پایگاه داده اضافه می‌کند. هیچ تنظیمی در Caddy یا nginx لازم نیست.
