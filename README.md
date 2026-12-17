# Australia 2027 · app de vuelos, alertas y presupuesto

Funciona sola, sin Claude:

- **Rastreador diario** (GitHub Actions, gratis). Cada mañana consulta Google Flights (solo ida, EUR, 1 adulto) para todos los días de la ventana: MAD→SYD, MAD→CNS, CNS→MAD, SYD→MAD y los vuelos internos SYD⇄CNS. Descarta los vuelos de 30 h o más. Calcula la combinación **más barata** y la **recomendada** y te avisa por **Telegram**.
- **App web** (GitHub Pages). Se instala en el móvil y en el ordenador y funciona sin conexión. Tiene resumen, precios por día, selector de vuelos, calculadora del presupuesto, historial con gráfica (descargable en CSV para Excel) y ajustes.

Cuándo avisa por Telegram: si el total por persona (vuelos + estancia) de la recomendada o de la más barata sube o baja un 5 % o más, o 50 € o más; si cambia cuál es la combinación recomendada o la más barata; si el total del viaje supera 3.800 €/persona; o si la consulta falla.

---

## Puesta en marcha (unos 15 minutos, solo la primera vez)

### 1. Crea el bot de Telegram
1. En Telegram, abre **@BotFather**, envía `/newbot` y elige un nombre. Te dará un **token** (algo como `123456:ABC-…`). Guárdalo.
2. Abre el chat con tu bot nuevo y envíale cualquier mensaje (por ejemplo «hola").
3. Abre en el navegador `https://api.telegram.org/bot<TOKEN>/getUpdates`, poniendo tu token en lugar de `<TOKEN>`. Busca `"chat":{"id":123456789` y apunta ese número: es tu **chat ID**.

### 2. Sube la app a GitHub
1. Crea una cuenta gratis en github.com si no la tienes.
2. Pulsa **New repository**. Ponle un nombre, por ejemplo `australia-2027`, márcalo como **Public** (GitHub Pages gratis lo necesita; solo se ven precios, no tus claves) y pulsa **Create**.
3. Pulsa **uploading an existing file** y arrastra **todo el contenido** de esta carpeta (también la carpeta oculta `.github`). Pulsa **Commit changes**.
   - Si tu ordenador no muestra `.github`, crea el archivo a mano: **Add file → Create new file**, escribe el nombre `.github/workflows/rastreo.yml` y pega el contenido de ese archivo.

### 3. Añade las claves de Telegram
En el repositorio ve a **Settings → Secrets and variables → Actions → New repository secret** y crea:
- `TELEGRAM_BOT_TOKEN`: el token del paso 1.
- `TELEGRAM_CHAT_ID`: tu chat ID.
- (Opcional) `PARALLEL_API_KEY`: reserva si Google bloquea la consulta (API de vuelos de Parallel).
- (Opcional) `SERPAPI_KEY`: segunda reserva.

### 4. Da permiso al rastreador para guardar datos
**Settings → Actions → General → Workflow permissions →** marca **Read and write permissions** y pulsa **Save**.

### 5. Publica la app
**Settings → Pages →** en *Source* elige **Deploy from a branch**, rama **main**, carpeta **/ (root)** y pulsa **Save**. En 1–2 minutos te dará la dirección, del tipo `https://TU-USUARIO.github.io/australia-2027/`.

Después edita `config.json` (icono del lápiz), pon esa dirección en `"url_app"` y guarda. Así los avisos de Telegram llevarán un enlace a la app.

### 6. Prueba
1. **Actions → Rastreo diario de vuelos → Run workflow →** elige `prueba-telegram` → **Run**. Te debe llegar un mensaje de prueba.
2. Repite con `consulta` para hacer la primera consulta real (tarda unos 3–5 minutos). Al acabar, la app muestra los precios del día.

### 7. Instala la app
- **iPhone (Safari):** abre la dirección → botón Compartir → **Añadir a pantalla de inicio**.
- **Android (Chrome):** abre la dirección → menú ⋮ → **Instalar app**.
- **Ordenador (Chrome o Edge):** icono de instalar en la barra de direcciones.

---

## Uso diario
- La consulta se hace sola cada día hacia las 7:17 (en invierno; 8:17 en verano). GitHub puede retrasarla unos minutos.
- **Consultar ahora:** en la app, **Ajustes → Consultar ahora**, o en GitHub **Actions → Run workflow**.
- **Cambiar fechas, días mínimos y máximos, € extra, límite o umbrales del aviso:** edita `config.json` en GitHub. Lo usará la siguiente consulta.
- En la pestaña **Vuelos** de la app puedes cambiar días mínimos y máximos y el € extra solo para ver opciones. Esos cambios no modifican los avisos.
- La **calculadora** se guarda en cada dispositivo. Para pasarla del ordenador al móvil: **Ajustes → Exportar** en uno e **Importar** en el otro.

## Qué hay en la carpeta
| Archivo | Para qué sirve |
|---|---|
| `index.html`, `manifest.webmanifest`, `sw.js`, `icons/` | La app |
| `config.json` | Parámetros del rastreador |
| `tracker/track.py`, `tracker/combos.py` | Rastreador: consulta, cálculo y Telegram |
| `.github/workflows/rastreo.yml` | Programación diaria en GitHub |
| `data/latest.json`, `data/history.json`, `data/state.json` | Precios del día, historial y referencias para las alertas. Se actualizan solos |

## Si Google bloquea la consulta
Google Flights no tiene API oficial. El rastreador lee la página igual que un navegador, usando la librería libre *fast-flights*. Normalmente funciona desde GitHub, pero si Google cambia su web o bloquea la consulta:
- Te llegará un aviso por Telegram y la app mostrará «Incompleto» o «Desactualizado».
- Plan B: si tienes el secret `PARALLEL_API_KEY`, el rastreador usa la API de vuelos de Parallel para los tramos que fallen. El orden de las fuentes se cambia en `config.json` → `"fuentes"`.
- Plan C: crea una cuenta gratis en **serpapi.com** y guarda tu clave como secret `SERPAPI_KEY`. El rastreador la usará solo para los tramos que fallen. El plan gratuito tiene un número limitado de búsquedas al mes; una consulta completa son 46.
- También puedes actualizar la librería: cambia la versión en `tracker/requirements.txt`.

Skyscanner no se compara automáticamente: no tiene API pública gratuita y bloquea las consultas automáticas.

## Coste
0 €. GitHub Actions y GitHub Pages son gratis e ilimitados para repositorios públicos.
