# themcdomain.uz

Bepul Minecraft subdomenlari uchun mini-platforma. Foydalanuvchilar ro'yxatdan
o'tadi, bitta hisobga maksimum 5 ta subdomen oladi va har birini o'z Minecraft
serverining IP/portiga ulaydi. DNS yozuvlari (A va `_minecraft._tcp` SRV)
admin tomonidan sozlangan Cloudflare API token orqali avtomatik yaratiladi.

## Stack

- Backend: Python (Flask)
- Frontend: HTML, CSS, vanilla JavaScript (animatsion neon-orange dizayn)
- Saqlash: oddiy JSON fayllar (`data/users.json`, `data/domains.json`, `data/config.json`)

## Ishga tushirish

```bash
cd free
pip install -r requirements.txt
python app.py
```

Sayt: <http://localhost:5000>

## Default admin

- Username: `admin`
- Parol: `admin123`

Birinchi kirgandan keyin parolni o'zgartiring (yoki `data/users.json` ni qo'lda tahrirlang).

## Admin panel — Cloudflare ulash

1. `admin` hisobi bilan kiring → `/admin`.
2. Cloudflare API token (Zone.DNS edit huquqi bilan) kiriting va saqlang.
3. Root domen va uning Cloudflare Zone ID ni qo'shing (masalan `themcdomain.uz`).
   Bir nechta root domen qo'shish mumkin — foydalanuvchi domen olishda
   `.uz` yoki boshqa root larni tanlay oladi.

## Foydalanuvchi oqimi

1. **Bosh sahifa** — progress bar (0-100%) yonadi, fonda asosiy sayt yuklanadi.
2. O'ng yuqorida `KIRISH` tugmasi → menyu (KIRISH / RO'YXATDAN O'TISH).
3. Ro'yxatdan o'tgach, **slayt-shou** ko'rsatiladi (animatsiya, bepul,
   nechta subdomen ishlayotgani, BOSHLASH tugmasi).
4. Dashboard chap menyu: **Domenlarim, Domen buyurtma, Sozlamalar, Profil**.
5. Domenlarim → bo'sh bo'lsa "Domen sotib olish" tugmasi.
6. Domen ustiga bosib **IP / Port** ni belgilang (TCP, Minecraft uchun mo'ljallangan).
7. Sozlamalar → **Eco Mode** yoqilsa barcha animatsiyalar o'chadi.

## API

| Yo'l | Metod | Tavsif |
|------|-------|--------|
| `/api/register` | POST | Ro'yxatdan o'tish |
| `/api/login` | POST | Kirish |
| `/api/logout` | POST | Chiqish |
| `/api/welcome/done` | POST | Slayt-shouni yopish |
| `/api/stats` | GET | Statistika (foydalanuvchilar, domenlar) |
| `/api/settings` | POST | Eco mode va boshqalar |
| `/api/domains` | GET | Mening domenlarim |
| `/api/domains` | POST | Yangi subdomen |
| `/api/domains/<id>/ip` | POST | IP/port belgilash + Cloudflare sync |
| `/api/admin/cloudflare` | POST | CF token saqlash (admin) |
| `/api/admin/roots` | POST | Root domen qo'shish (admin) |
| `/api/admin/roots/<d>/toggle` | POST | Root yoqish/o'chirish |
| `/api/admin/roots/<d>/delete` | POST | Root o'chirish |

## Eslatmalar

- Olingan domenni qaytarib o'chirib bo'lmaydi (talab bo'yicha).
- Cloudflare integratsiyasi tokensiz ham ishlaydi — yozuvlar lokal saqlanadi.
- TCP forwarding faqat Minecraft uchun (SRV = `_minecraft._tcp`).
