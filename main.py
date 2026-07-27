import gspread
import pandas as pd
from google.oauth2.service_account import Credentials
from googleapiclient.discovery import build
from pathlib import Path

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
    "https://www.googleapis.com/auth/drive",
]
FOLDER_ID = "18JQGH0GL7v7w-B0FP21bF5A5LqSBAXV1"
SALIDA = "star_python"

BASE = Path(__file__).parent
creds = Credentials.from_service_account_file(BASE / "credenciales.json", scopes=SCOPES)
drive = build("drive", "v3", credentials=creds)
gc = gspread.authorize(creds)

res = drive.files().list(
    q=f"'{FOLDER_ID}' in parents and mimeType='application/vnd.google-apps.spreadsheet'",
    fields="files(id, name)",
    supportsAllDrives=True,
    includeItemsFromAllDrives=True,
).execute()
archivos = {f["name"]: f["id"] for f in res["files"]}


def leer(parte, pestana):
    nombre = next(n for n in archivos if parte in n)
    df = pd.DataFrame(gc.open_by_key(archivos[nombre]).worksheet(pestana).get_all_records())
    df.columns = [str(c).strip() for c in df.columns]
    print(f"\n{nombre} / {pestana}  ({len(df)} filas)\n{list(df.columns)}")
    return df


def llave(s):
    return s.astype(str).str.strip()


# ---------- leer ----------
so    = leer("so_listo_lifepod_2026", "consolidado")
stock = leer("stock_listo_lifepod_2026", "Sheet1")
dso   = leer("dim_so_productos_listo", "Hoja1")
dstk  = leer("dim_stock_productos_listo", "Hoja1")
dest  = leer("dim_estaciones_listo_2026", "Hoja1")

# ---------- llaves ----------
so["_bar"], so["_est"] = llave(so["COD BARRA"]), llave(so["COD_ESTACION"])
stock["_art"], stock["_est"] = llave(stock["Material"]), llave(stock["Centro"])
dso["_bar"] = llave(dso["Barcode"])
dso = (
    dso.assign(_completo=dso["codigo articulo"].astype(str).str.strip().ne(""))
       .sort_values("_completo", ascending=False)
       .drop_duplicates(subset="_bar", keep="first")
       .drop(columns="_completo")
       .reset_index(drop=True)
)
print(f"dim_so_productos deduplicada: {len(dso)} filas")
dstk["_art"] = llave(dstk["codigo articulo"])
dest["_est"] = llave(dest["Código"])

d = dso[dso["_bar"].duplicated(keep=False)].sort_values("_bar")
print("\n--- barcodes repetidos en dim_so_productos ---")
print(d.to_string())
print("\nfilas identicas:", int(dso.duplicated().sum()))
print("codigo articulo repetidos:", int(dso["codigo articulo"].duplicated().sum()))



dest = dest.rename(columns={
    "Estación": "Estacion_dim",
    "Dirección": "Direccion",
    "Prov.": "Provincia",
    "Dpto.": "Departamento",
})

# ---------- control: llaves repetidas en las dimensiones ----------
print("\n--- llaves repetidas en dimensiones ---")
for n, df, k in [("dim_so_productos", dso, "_bar"),
                 ("dim_stock_productos", dstk, "_art"),
                 ("dim_estaciones", dest, "_est")]:
    rep = int(df[k].duplicated().sum())
    print(f"{n}: {rep}" + ("   <-- OJO, va a inflar filas" if rep else ""))

# ---------- cruces ----------
star_so = (
    so.merge(dso.drop(columns=["Barcode"]), on="_bar", how="left", suffixes=("", "_prod"))
      .merge(dest.drop(columns=["Código"]), on="_est", how="left", suffixes=("", "_est"))
      .drop(columns=["_bar", "_est"])
)

star_stock = (
    stock.merge(dstk.drop(columns=["codigo articulo"]), on="_art", how="left", suffixes=("", "_prod"))
         .merge(dest.drop(columns=["Código"]), on="_est", how="left", suffixes=("", "_est"))
         .drop(columns=["_art", "_est"])
)

print("\n--- control de filas ---")
print(f"so:    {len(so)} -> star_so:    {len(star_so)}")
print(f"stock: {len(stock)} -> star_stock: {len(star_stock)}")

# ---------- salida ----------
if SALIDA in archivos:
    sh = gc.open_by_key(archivos[SALIDA])
else:
    nuevo = drive.files().create(
        body={
            "name": SALIDA,
            "mimeType": "application/vnd.google-apps.spreadsheet",
            "parents": [FOLDER_ID],
        },
        fields="id",
        supportsAllDrives=True,
    ).execute()
    sh = gc.open_by_key(nuevo["id"])
    print(f"\ncreado {SALIDA}: {nuevo['id']}")


def volcar(nombre, df):
    df = df.fillna("").astype(str)
    filas, cols = len(df) + 10, len(df.columns) + 2
    try:
        ws = sh.worksheet(nombre)
        ws.clear()
        ws.resize(rows=filas, cols=cols)
    except gspread.WorksheetNotFound:
        ws = sh.add_worksheet(nombre, rows=filas, cols=cols)
    ws.update([df.columns.tolist()] + df.values.tolist(), value_input_option="USER_ENTERED")
    print(f"{nombre}: {len(df)} filas escritas")


print()

if len(star_so) != len(so):
    print(f"\nOJO: star_so inflado ({len(so)} -> {len(star_so)}). No se escribe.")
else:
    volcar("star_so", star_so)
volcar("star_stock", star_stock)