# Naxa Aim Sensi Detector (NASD)

**Encuentra tu sensibilidad ideal de VALORANT jugando KovaaK's u open-aim. Gratis.**

Una alternativa gratuita a Oblivity: no inventa pruebas nuevas, sino que lee los resultados de los aim trainers que ya usas y te guía, ronda a ronda, hasta tu sensibilidad ideal.

---

## ⬇️ Descargar

**[👉 Descargar Naxa Aim Sensi Detector (.zip)](https://github.com/NaxaDev/naxa-aim-sensi-detector/raw/main/Naxa-Aim-Sensi-Detector.zip)**

(O arriba a la derecha: botón verde **Code → Download ZIP**.)

## 🛠️ Instalar (solo la primera vez)

1. **Instala Python 3** desde https://www.python.org/downloads/
   ⚠️ En el instalador marca la casilla **"Add python.exe to PATH"**.
2. **Descomprime** el .zip donde quieras (por ejemplo en el Escritorio). No lo abras desde dentro del zip.
3. Haz **doble click en `Iniciar.pyw`**. La primera vez instala un componente pequeño (`cramjam`) y tarda unos segundos.

Necesitas tener **KovaaK's** (Steam) u **[open-aim](https://github.com/unkwsr/open-aim)** instalado. Solo Windows.

## 🎯 Cómo se usa

1. Arriba eliges **KovaaK's** u **open-aim** (puedes cambiar cuando quieras).
2. En **Prueba guiada** pon tu DPI, la sensibilidad para empezar y un escenario (mejor uno *estable* de flicks / angle hold).
3. El programa te dice qué sensibilidad poner. Cada ronda son **4 partidas (A, B, B, A)** con dos sensibilidades.
4. La que rinde mejor se queda y la otra se acerca. Al final te da tu **sensibilidad para VALORANT**, con **eDPI** y **cm/360**, y te explica por qué.

Otras pestañas: **Historial** (tu progreso por escenario) y **Qué significa cada dato** (qué es cada estadística y por qué importa).

### KovaaK's
- Pon la escala de sensibilidad en **"Valorant"** (Settings → Sensitivity).
- No pauses las partidas de la prueba (las pausadas no cuentan).
- Si no encuentra tu KovaaK's: botón **Cambiar carpeta** → `...\steamapps\common\FPSAimTrainer\FPSAimTrainer\stats`

### open-aim
- Deja el programa abierto mientras juegas: open-aim no guarda la sensibilidad de cada partida, así que el programa la anota en vivo.
- Al terminar cada partida espera el pitido antes de cambiar la sensibilidad (1 pitido = registrada, 2 pitidos = cambia la sens).

## 💡 Consejos
- Haz la prueba descansado y después de 5 min de calentamiento.
- La sens final va tal cual en VALORANT. Úsala una semana antes de juzgarla.
- Ninguna prueba distingue 0.44 de 0.45: te lleva a la zona correcta (±5 %) y dentro de ella elige la más cómoda.

## 🔒 Seguridad
- **Solo lee** las estadísticas de KovaaK's / open-aim. No modifica nada de esos programas ni toca VALORANT (nada que ver con el anticheat).
- Código abierto: puedes revisar todo lo que hace en la carpeta `programa/`.

## ❓ Problemas
- **`Iniciar.pyw` no hace nada** → no tienes Python o no marcaste "Add python.exe to PATH". Reinstala Python marcando esa casilla.
- Cualquier otro problema: abre un *Issue* aquí en GitHub con una captura.

---

Hecho por **Naxa** · [twitch.tv/naxafps](https://twitch.tv/naxafps)
