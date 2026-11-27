"""Genera los dos PDF de entrega desde los recibos congelados."""
import csv
import json
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from pypdf import PdfReader, PdfWriter

from reportlab.lib import colors
from reportlab.lib.utils import ImageReader
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Image,PageBreak,Paragraph,Preformatted,SimpleDocTemplate,Spacer,Table,TableStyle

D=Path("docs")
E=D/"evidencia/fase_4_5"
INK=colors.HexColor("#15283d")
TEAL=colors.HexColor("#136d70")
MUTE=colors.HexColor("#456077")
BG=colors.HexColor("#f1f7f8")
FONTDIR=Path(".venv/Lib/site-packages/matplotlib/mpl-data/fonts/ttf")
if not FONTDIR.is_dir():
    FONTDIR=next(iter(Path(".venv/lib").glob("python*/site-packages/matplotlib/mpl-data/fonts/ttf")),Path())
DEFAULT="Helvetica"
BOLD="Helvetica-Bold"
if (FONTDIR/"DejaVuSans.ttf").is_file():
    DEFAULT,BOLD="PSetSans","PSetBold"
    pdfmetrics.registerFont(TTFont(DEFAULT,str(FONTDIR/"DejaVuSans.ttf")))
    pdfmetrics.registerFont(TTFont(BOLD,str(FONTDIR/"DejaVuSans-Bold.ttf")))
TITLE=ParagraphStyle("titulo",fontName=BOLD,fontSize=23,leading=28,textColor=INK,spaceAfter=19)
BODY=ParagraphStyle("texto",fontName=DEFAULT,fontSize=10.5,leading=16,textColor=INK,spaceAfter=13)
SUB=ParagraphStyle("subtitulo",fontName=BOLD,fontSize=13,leading=18,textColor=TEAL,spaceAfter=12)
SMALL=ParagraphStyle("nota",parent=BODY,fontSize=8.7,leading=13,textColor=MUTE)


def p(text,style=BODY):
    return Paragraph(escape(text),style)


def figure(filename,width=486):
    native_width,native_height=ImageReader(str(filename)).getSize()
    return Image(str(filename),width=width,height=width*native_height/native_width)


def rows_table(rows,widths):
    obj=Table(rows,colWidths=widths,repeatRows=1)
    obj.setStyle(TableStyle([("BACKGROUND",(0,0),(-1,0),TEAL),("TEXTCOLOR",(0,0),(-1,0),colors.white),
        ("FONTNAME",(0,0),(-1,-1),DEFAULT),("FONTNAME",(0,0),(-1,0),BOLD),("FONTSIZE",(0,0),(-1,-1),9),
        ("ROWBACKGROUNDS",(0,1),(-1,-1),(colors.white,BG)),("BOTTOMPADDING",(0,0),(-1,-1),7),
        ("TOPPADDING",(0,0),(-1,-1),7)]))
    return obj


def footer(c,doc):
    c.setStrokeColor(BG)
    c.line(50,49,A4[0]-50,49)
    c.setFont(DEFAULT,8)
    c.setFillColor(MUTE)
    c.drawString(50,35,"PSet #4 · Prototipo académico · Jordi Adrián Farinango Andrango")
    c.drawRightString(A4[0]-50,35,str(doc.page))


def technical():
    story=[]
    def page(title,*sections):
        if story:
            story.append(PageBreak())
        story.append(p(title,TITLE))
        for section in sections:
            story.append(p(section) if isinstance(section,str) else section)
    page("Priorización de obligaciones prediales",
        p("Documento técnico · PSet #4",SUB),
        "El prototipo estima, al emitir cada obligación predial urbana, si quedará saldo positivo al cierre inclusivo del día 90. La etiqueta madura el día 91. La unidad es la obligación y sus predictores están disponibles a emisión.",
        "La decisión propuesta es revisar obligaciones y autorizar individualmente cualquier contacto. El programa no modifica saldos ni envía recordatorios reales. El costo académico es (FP + 3 × FN) / N. Se compara contra una regla académica, una referencia por importe y no actuar.",
        "ROC-AUC es la referencia de discriminación. La logística usa 0,54 como umbral de recomendación individual. La operación semanal ordena por score, aplica un cupo del 10 % y desempata por huella de clave. Se evaluaron también 5 % y 20 %.",
        "Resultado. En 384 casos sintéticos de producción, el costo agregado bajó 2,71 % frente a la regla y 8,89 % frente a no actuar. La meta de reducción del 10 % quedó sin alcanzar. Los costos representan unidades académicas.")
    page("Arquitectura de extremo a extremo",figure(D/"arquitectura.png"),Spacer(1,15),
         "Kestra orquesta cargas y recuperaciones secuenciales. PostgreSQL conserva el estado. Bridge valida la fuente y escribe por transacción. dbt organiza capas y Spark materializa la OBT conciliada. Snowflake conserva las tablas y recibos.",
         "El Registry vincula modelo, versión y corrida. FastAPI y el batch puntúan con el modelo aprobado. La llegada de etiquetas habilita el monitoreo. Streamlit lee las métricas y el buzón de alertas. La promoción exige una decisión humana.")
    parity=E/"paridad-aislada.json"
    iso=("El ensayo aislado ejecutó la reconciliación Kestra, dbt build y Spark. Spark produjo 2.000 filas de 2019 con "
         "20 columnas y huella histórica idéntica. Las vistas de dbt quedaron solo en PSET4_VALIDACION_AISLADA."
         if parity.exists() else "El informe de auditoría identifica el alcance verificado de cada ensayo aislado.")
    page("Fuente, calidad y grano",figure(D/"modelo_dimensional.png"),Spacer(1,14),
         "La fuente sintética contiene 12.000 obligaciones y 18.988 movimientos. El ledger registra claves, conteos, huellas y ejecuciones por cohorte. Bronze admite solo ventanas confirmadas. Silver normaliza contexto y fechas. Gold conserva dos hechos y dos roles de fecha. Spark devuelve una sola fila de OBT por obligación.",
         iso,
         "La relectura validó importes, referencias, saldos, nulos, grano y paridad de los 20 campos. El retry vuelve a cotejar el ledger antes de escribir. Se conservaron las ejecuciones de calendario y backfill. La anulación legal requiere una fuente y verificación futuras.")
    page("Modelado y selección",
         "La EDA parte de la OBT autenticada. La maduración llevó a separar 9.510 obligaciones de desarrollo, 490 embargadas y 2.000 del hold-out de 2024. Se conservaron ocho predictores de emisión. Importes, calendario, zona, uso y faltantes justificaron el preprocesamiento y el control por cortes.",
         "Las tres ventanas temporales evaluaron baselines y candidatos convencionales, TabPFN y prompting local. Se probaron 90 configuraciones convencionales. TabPFN completó tres folds con una configuración y conserva el tuning literal pendiente.",
         "El SVC se calibró con subventanas temporales y la logística conservó su probabilidad nativa. Una evaluación de 4.000 obligaciones sintéticas nuevas selló predicciones antes de revelar etiquetas. La diferencia de AUC fue inconcluyente y el costo empató. La menor variabilidad entre cohortes favoreció logística.",
         "El champion v1 corresponde al run 460a2ac4d2a84f6bae55cce0639177dc. Ambos pipelines reprodujeron sus scores desde sus aliases con diferencia máxima 0. El máximo teórico de mejora en la evaluación independiente al cupo principal fue 9,36 %.")
    sample=json.loads(Path("tests/fixtures/fase_4_1/muestra.json").read_text(encoding="utf8"))[0]
    sample_lines = [f"  {json.dumps(name)}: {json.dumps(value)}" for name, value in sample.items()]
    request = "POST /predecir, Idempotency-Key: <UUID>\n{\n" + ",\n".join(sample_lines) + "\n}"
    code = ParagraphStyle("ejemplo", fontName="Courier", fontSize=9, leading=14,
                          textColor=INK, spaceAfter=12)
    page("Despliegue y operación",
         "Iniciar un batch diario permite que la revisión de la semana disponga de emisiones recientes y permite recuperar fallos en el siguiente ciclo. El ensayo tuvo 48 emisiones por semana, unas 7 por día en promedio. Es un volumen sintético. Si la decisión exigiera acción inmediata por emisión, convendría online con objetivos de disponibilidad y latencia.",
         "Enviar POST /predecir con un UUID en Idempotency-Key y las ocho features de api/esquemas.py. La muestra fija reside en tests/fixtures/fase_4_1/muestra.json. El recibo real verificó probabilidad 0,637009, decisión revisar y versión 1. Un campo inválido produce 422 y la reutilización del UUID con datos distintos produce 409.",
         Preformatted(request, code),
         Preformatted('HTTP 200 { "probabilidad": 0.637009, "decision": "revisar",\n  "version": "1", "respaldo": false, ... }', code),
         "La persistencia serializa por fila de control. Tres solicitudes concurrentes y un reintento coincidieron en el mismo resultado y una sola fila almacenada. CI cubre contrato, reproducción de métricas, negocio, respaldo y controles locales. CI usa la muestra congelada. Snowflake, el scheduler, el tablero y las decisiones humanas se verifican localmente fuera de CI. Los workflows y GHCR quedan pendientes de publicación.")
    page("Simulación, deriva y alertas",
         "Kestra puntuó ocho semanas de 2027 con 384 claves, en lote y sin tráfico de la API individual. Un 503 controlado después de COMMIT se reconcilió sin duplicados. El ranking se selló con cero etiquetas visibles. Snowflake liberó 48 etiquetas por corte de maduración.",
         "El lote 08 aumentó el área logarítmica media y la escala temporal de oportunidades de pago. PSI y KS confirmaron la señal de área. El costo del modelo superó a la regla por 0,08333 en esa semana.",
         "Se conservaron 21 alertas, incluidas 14 señales estacionales en los lotes regulares frente al entrenamiento anual. Para una futura calibración, se evaluaría una referencia del mismo mes y se congelaría antes de medir nuevos lotes.",
         "El tablero distingue el tiempo de inferencia del batch y el transporte de Kestra. La API /predecir no tiene tráfico atribuible en esta simulación. AUC por lote se compara con media CV 0,570464 y DE 0,002261. La señal de datos sola no habilita el ajuste.",
         rows_table([["Condición", "Ventana", "Destinatario / acción"],
                     ["PSI ≥ 0,25 y Holm < 0,05", "1 lote", "Datos. Revisar mezcla y estacionalidad"],
                     ["Costo v1 supera regla por ≥ 0,05", "1 lote", "Modelo. Revisar decisiones y errores"],
                     ["5xx inesperado o dato inválido", "1 lote", "Operación. Reconciliar y revisar fuente"],
                     ["Pérdida AUC y exceso de costo", "2 lotes maduros", "Modelo. Abrir revisión de ajuste"]],
                    [200,105,181]))
    source=list(csv.DictReader((E/"costos-documento.csv").open(encoding="utf8")))
    table=[["Lote semanal","Modelo v1","Regla académica","Sin actuar"]]
    for i,row in enumerate(source,1):
        table.append([f"{i:02}",*(f"{float(row[k]):.3f}" for k in ("champion","regla_academica","sin_recordatorios"))])
    page("¿Valió la pena revisar los casos priorizados?",figure(E/"costo-por-lote.png"),Spacer(1,12),
         rows_table(table,[100,128,128,130]), Spacer(1,12),
         "Sí dentro de la simulación agregada. El champion identificó 22 de 210 positivos bajo el cupo y la regla identificó 18. La ventaja fue irregular y se revirtió en el lote 08. Las cifras no estiman pagos adicionales ni efecto causal de un recordatorio.",
         "El panel separado marca el reajuste por calendario y el rechazo de v3 en 2029-t2. Los dos valores del hold-out corresponden a las mismas obligaciones y se distinguen de la serie semanal de 2027.")
    page("Ética, supervisión y retirada",
         "La evaluación por zona, uso y canal reportó AUC, tamaño y tasas de contacto. El 10 % global concentró contacto en uso comercial. Esa diferencia es importante para las personas y para la capacidad de revisión. Con datos sintéticos no se certifica equidad ni se valida una política municipal.",
         "El personal de recaudación asumiría el tiempo de revisión por falsos positivos. La persona contribuyente podría recibir una comunicación innecesaria. Un falso negativo deja una oportunidad de revisión sin priorizar y recae en quien administra el seguimiento.",
         "Se conserva revisión humana antes de contactar. Corroborar vigencia, interpretar casos límite y registrar el motivo de cualquier cambio. El interruptor manual y el respaldo automático de regla académica se probaron.",
         "Retirada. Una huella, firma o linaje incompatible bloquea el modelo y deriva a respaldo. Tres sondas consecutivas con respaldo automático requieren revisión de disponibilidad y rollback. Dos ventanas maduras con costo superior a la regla exigen revisar o retirar el modelo del prototipo.")
    page("Reentrenamiento y publicación",
         "Con deriva persistente en 2028, ninguno de los cuatro lotes cumplió el disparador por pérdida de desempeño. El ciclo real de Kestra se activó por calendario y reutilizó el pipeline de logística con 1.600 etiquetas maduras. La comparación reservó 400 casos de 2029-t2.",
         "La promoción requiere ocho semanas o más, ahorro de al menos 0,05 por obligación, IC95 % de costo por debajo de cero y no inferioridad de AUC dentro de max(0,02, 2 × DE histórica). Kestra exige decisión humana tras la comparación.",
         "El challenger v3 costó 1,905 frente a 1,885 de v1, con diferencia +0,020 e IC95 % [−0,0611, +0,0990]. Tampoco cumplió el margen de AUC. La persona revisora rechazó la promoción. FastAPI sirvió v1. El rollback v1 a v2 a v1 comprobó la carga por alias sin reconstruir y fue una prueba técnica anterior.",
         "CD usa un SHA porque el código ya pasó pruebas. Un modelo cambia la decisión sobre obligaciones y exige evidencia madura y aprobación. Los mecanismos se gobiernan por separado.",
         "Pendientes de publicación. Incorporar capturas, grabar y enlazar el video, revisar el paquete público y verificar los workflows remotos cuando se autorice. El análisis sigue siendo académico. TabPFN conserva el tuning literal pendiente y el objetivo de negocio queda abierto.",
         p("Anexos en docs/historial y docs/cambios.md. La matriz y el procedimiento de video acompañan este documento. El enlace del video se incorpora tras grabación y aprobación.",SMALL))
    body = BytesIO()
    SimpleDocTemplate(body,pagesize=A4,topMargin=52,bottomMargin=62,
                      leftMargin=50,rightMargin=50,title="PSet #4 · Documento técnico",author="Jordi Adrián Farinango Andrango").build(
                          story,onFirstPage=footer,onLaterPages=footer)
    report = PdfReader(body)
    assert len(report.pages) <= 12
    writer = PdfWriter()
    writer.append(report, outline_item="Documento técnico")
    for number in (1, 2, 3):
        file = D / "historial" / f"PSet{number}_memo_Farinango_Andrango.pdf"
        writer.append(file, outline_item=f"Anexo PSet #{number}", import_outline=False)
    writer.add_metadata({"/Title": "PSet #4 · Documento técnico", "/Author": "Jordi Adrián Farinango Andrango"})
    writer.write(D / "PSet4_memo_Farinango_Andrango.pdf")


def executive():
    file=D/"PSet4_presentacion_Farinango_Andrango.pdf"
    size=(960,540)
    c=Canvas(str(file),pagesize=size)
    c.setTitle("PSet #4 · Presentación ejecutiva")
    c.setAuthor("Jordi Adrián Farinango Andrango")
    headline=ParagraphStyle("slide",fontName=BOLD,fontSize=31,leading=39,textColor=INK)
    body=ParagraphStyle("slideBody",fontName=DEFAULT,fontSize=17,leading=25,textColor=INK)
    book=[
      ("Priorizar revisiones del predial urbano","Una prueba académica para organizar el trabajo de seguimiento en Cayambe.",None,None),
      ("El problema es decidir qué revisar primero","El universo de obligaciones supera la capacidad de revisión. El objetivo es detectar qué casos podrían conservar saldo a 90 días.",None,None),
      ("La decisión se toma una vez por semana","Se ordenan las nuevas obligaciones y se revisan hasta el 10 % disponible. Una persona comprueba el caso y autoriza cualquier contacto.","10 %",None),
      ("De la emisión a la revisión","Cada puntuación queda asociada con los datos que se usaron, la versión que la produjo y la evidencia disponible.",None,"architecture"),
      ("El costo de revisión bajó en la simulación","El costo académico por obligación fue 1,495 con el modelo, 1,536 con la regla y 1,641 sin actuar. Se evaluaron las mismas 384 obligaciones.","−2,71 %",None),
      ("La ventaja cambia de una semana a otra","En la semana 08, con un cambio inducido, el modelo costó más que la regla. En la simulación completa, el descenso quedó por debajo de la meta de 10 %.",None,"cost"),
      ("Una predicción equivocada tiene responsables","Un falso positivo consume capacidad de revisión y puede incomodar a una persona. Un falso negativo deja una ocasión de seguimiento sin priorizar.",None,None),
      ("Las señales se revisan antes de actuar","El tablero separa las señales estacionales del cambio inducido. La regla de respaldo está disponible si el servicio se degrada o falla.",None,None),
      ("La persona revisora conservó el modelo vigente","El ajuste por calendario costó 1,905 frente a 1,885 del modelo anterior. La persona revisora rechazó el cambio y el servicio conservó v1.",None,None),
      ("Siguiente decisión · preparar un piloto autorizado","Ajustar el prototipo bajo supervisión. Confirmar costos y capacidad con el área responsable y medir qué contactos generan valor. La evidencia actual es simulada.",None,None),
    ]
    def draw(txt,style,x,y,w):
        para=p(txt,style)
        _,h=para.wrap(w,425)
        para.drawOn(c,x,y-h)
        return h
    for i,(title,message,kpi,art) in enumerate(book,1):
        c.setFillColor(colors.white); c.rect(0,0,*size,fill=1,stroke=0)
        c.setFillColor(BG); c.rect(0,0,960,9,fill=1,stroke=0)
        c.setFillColor(TEAL); c.setFont(BOLD,12); c.drawString(56,492,"PREDIAL URBANO  /  PROTOTIPO ACADÉMICO")
        draw(title,headline,56,446,840)
        if art=="architecture":
            labels=("Emisiones","Registro y validación","Lista de revisión","Decisión humana")
            for j,label in enumerate(labels):
                x=57+j*217
                c.setFillColor(BG); c.roundRect(x,247,193,65,9,fill=1,stroke=0)
                c.setFillColor(INK); c.setFont(BOLD,12); c.drawCentredString(x+96,275,label)
                if j<3:
                    c.setStrokeColor(TEAL); c.line(x+195,279,x+215,279)
            draw(message,body,57,205,830)
        elif art=="cost":
            c.drawImage(str(E/"costo-por-lote.png"),56,109,640,249,mask="auto")
            draw(message,body,713,337,193)
        elif kpi:
            c.setFillColor(TEAL); c.setFont(BOLD,82); c.drawString(52,234,kpi)
            draw(message,body,57,195,790)
        else:
            c.setFillColor(BG); c.roundRect(56,147,842,154,13,fill=1,stroke=0)
            draw(message,body,81,257,779)
        c.setFillColor(MUTE); c.setFont(DEFAULT,10)
        c.drawString(56,41,"Jordi Adrián Farinango Andrango")
        c.drawRightString(905,41,f"{i:02} / 10")
        c.showPage()
    c.save()


if __name__=="__main__":
    technical()
    executive()
