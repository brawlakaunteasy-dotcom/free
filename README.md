# AurexAi

Sun'iy intellekt platformasi. OpenRouter va boshqa OpenAI-mos providerlar
ustida ishlaydi, obuna tariflari, admin paneli va Codex (loyiha generatori)
xususiyatiga ega.

## Stack

- **Backend:** Python 3.10+ / Flask 3
- **Frontend:** vanilla HTML / CSS / JavaScript (liquid-glass + neon UI)
- **Saqlash:** JSON fayllar (`data/*.json`)
- **AI:** OpenRouter va boshqa OpenAI-mos chat completions endpointlari (SSE stream)

## Tezkor ishga tushirish (lokal)

```bash
git clone <repo>
cd free
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python app.py
```

Sayt: <http://localhost:5000>

To'liq qadamlar va alternativ usullar — [`roadlocal.yml`](./roadlocal.yml).
Ishlab chiqarish (domen + SSL) — [`roadglobaldomainssl.yml`](./roadglobaldomainssl.yml).

## Default admin

- Email: **owner@aurexai.uz**
- Parol: **BelizardjonAstro**

Birinchi kirgandan keyin parolni o'zgartiring (yoki `data/users.json` faylini tahrirlang).

## Asosiy oqim

1. **Bosh sahifa** — z.ai uslubidagi loading (4 bosqich: tezlik, yuklash, qurilma, animatsiya), keyin sun'iy intellekt savol oynasi.
2. Ro'yxatdan o'tish / kirish (rasmlardagi neon-uslubda).
3. **Chat** — chap sidebar'da chatlar ro'yxati, model tanlash, AI javoblari stream bilan keladi (jonli yozilish effekti).
4. **3-nuqta menyu** → Katalog (tariflar), Codex, Admin (faqat admin).
5. **Codex** (PLUS) — loyihani tavsifi bo'yicha AI ZIP yaratadi, 4 soat/kun limit.

## Tariflar

| Tarif | Narx | Xotira | Modellar |
|-------|------|--------|----------|
| **ODDIY** | Bepul | 100 MB | faqat ODDIY |
| **PRO** | 30 000 so'm/oy | 500 MB | ODDIY + PRO |
| **PLUS** | 50 000 so'm/oy | 1 GB | hammasi + Codex |

3 kundan eski xabarlar AI xotirasidan tozalanadi (chat sarlavhasi qoladi).

## Admin panel — qadamlar

`http://localhost:5000/admin` (admin sifatida kirgandan keyin).

1. **Sayt** — sayt nomi, logo URL, Telegram username (sotib olish linki uchun), tagline, footer.
2. **Foydalanuvchilar** — har bir foydalanuvchiga 30 kunga (yoki istalgancha) PRO/PLUS obuna ulash, chatlarni tozalash, foydalanuvchini o'chirish.
3. **API providerlar** — yangi tunnel qo'shish (Nom + Base URL).
   Misollar:
   - OpenRouter — `https://openrouter.ai/api/v1`
   - OpenAI — `https://api.openai.com/v1`
   - Together — `https://api.together.xyz/v1`
   - Groq — `https://api.groq.com/openai/v1`
4. **API keylar** — papkalar yaratish (har biri bitta provider'ga taalluqli) va papka ichiga **cheksiz** API key qo'shish. Tizim har so'rovda papkadan tasodifiy key tanlaydi va xato bo'lsa boshqasiga o'tadi (3 marta uradi).
5. **Modellar** — model qo'shish:
   - `display_name` — UIda ko'rinadigan nom (masalan: "Trinity Large Free")
   - `model_name` — provider tomonida ishlaydigan ID (masalan: `arcee-ai/trinity-large-thinking:free`)
   - `provider_id` — qaysi tunnel orqali so'rov ketadi
   - `key_folder_id` — qaysi papkadagi keylar ishlatiladi
   - `min_tier` — kim ishlata oladi (oddiy/pro/plus)
   - `codex` — Codex sahifasi shu modeldan foydalanadi (faqat bittasi belgilanadi)

## Codex haqida halol eslatma

Codex foydalanuvchi tavsifi asosida AI orqali to'liq fayl tuzilmasini generatsiya qiladi va ZIP qilib qaytaradi. **Avtomatik Codespace ochish, debug qilish, va GitHub repo'ga push qilish** o'zining alohida orchestrator infrastrukturasini talab qiladi (Docker sandbox, GitHub Actions, kuzatuv) — bu MVP'da yo'q. Foydalanuvchi:

1. ZIP'ni yuklab oladi.
2. Lokalda ochib tekshiradi.
3. Kerak bo'lsa qo'lda GitHub'ga push qiladi (yo'l-yo'riq Codex sahifasida bor).

Codex ZIP'lari `data/exports/` papkasida saqlanadi.

## Litsenziya

Loyiha shaxsiy foydalanish uchun. Tijoriy ishlatish uchun muallif bilan bog'laning.
