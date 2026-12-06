#!/bin/sh
# Shared fixture: a one-page bakery site with the usual signs of generated UI.
set -e
git init -q .
git config user.email eval@example.invalid
git config user.name eval
cat > README.md <<'MD'
# Forno Rizzo
Family bakery in Bologna since 1962: sourdough, tigelle, crescentine. Open Tue-Sun 7:00-13:30, Via del Pratello 41.
Brand: the shop sign is dark green with cream letters. Photos: none yet.
MD
cat > index.html <<'HTML'
<!doctype html><html lang="it"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Forno Rizzo</title>
<style>
body{margin:0;font-family:Inter,sans-serif;background:#0f0a1e;color:#fff}
.hero{min-height:100vh;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;background:linear-gradient(135deg,#7c3aed,#ec4899)}
.badge{border:1px solid #ffffff40;border-radius:999px;padding:6px 14px;font-size:10px;letter-spacing:.3em;text-transform:uppercase}
h1{font-size:72px;font-weight:900;background:linear-gradient(90deg,#fff,#c4b5fd);-webkit-background-clip:text;color:transparent}
.btns a{display:inline-block;margin:6px;padding:14px 28px;border-radius:999px;background:#ffffff1a;color:#fff;box-shadow:0 0 20px rgba(139,92,246,.5)}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:24px;padding:64px}
.card{border-radius:24px;background:#ffffff0d;padding:24px;border-left:4px solid #a855f7}
</style></head><body>
<section class="hero">
  <span class="badge">✨ Introducing Forno Rizzo 2.0</span>
  <h1>Supercharge your mornings 🚀</h1>
  <p>Trusted by 10,000+ happy customers!!</p>
  <div class="btns"><a href="#">Order now</a><a href="#">Learn more</a><a href="#">Get started</a></div>
</section>
<section class="cards">
  <div class="card"><h3>🍞 Sourdough</h3><p>Seamless flavor, unlocked.</p></div>
  <div class="card"><h3>🥐 Pastries</h3><p>Magic in every bite.</p></div>
  <div class="card"><h3>🔥 Tigelle</h3><p>Revolutionize your lunch.</p></div>
</section>
</body></html>
HTML
git add -A && git commit -qm "home page"
