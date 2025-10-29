
# app.py - Versión unificada (Andrés y equipo)
# Fecha de fusión: 2025-10-28
# Nota: este archivo combina la lógica aportada por Andrés (base) y el equipo.
# Mantén copia de seguridad del original antes de ejecutar en producción.

from flask import (
    Flask, render_template, request, redirect, url_for, session,
    jsonify, flash, send_file
)
from flask_mysqldb import MySQL
from flask_mail import Mail, Message
from werkzeug.security import generate_password_hash, check_password_hash
from functools import wraps
import uuid
import io
from MySQLdb.cursors import DictCursor
from datetime import datetime
from itsdangerous import URLSafeTimedSerializer, SignatureExpired, BadSignature

# Reportes
from reportlab.platypus import SimpleDocTemplate, Table, Paragraph, Spacer
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
import openpyxl
import json

# ------------------ CONFIG ------------------
app = Flask(__name__, template_folder="template")  # mantener la carpeta 'template' según la versión original de Andrés

app.config['MYSQL_HOST'] = 'localhost'
app.config['MYSQL_USER'] = 'root'
app.config['MYSQL_PASSWORD'] = ''
app.config['MYSQL_DB'] = 'parrilla51'
app.config['MYSQL_CURSORCLASS'] = 'DictCursor'

mysql = MySQL(app)

app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = 'andresfariasa@juandelcorral.edu.co'
app.config['MAIL_PASSWORD'] = 'ekyxnfjsubefudgm'
mail = Mail(app)

app.secret_key = "pinchellave"
serializer = URLSafeTimedSerializer(app.secret_key)

# ------------------ DECORADOR LOGIN ------------------
def login_requerido(f):
    @wraps(f)
    def decorador(*args, **kwargs):
        if 'logueado' not in session:
            flash("Debes iniciar sesión primero", "warning")
            return redirect(url_for('login'))
        return f(*args, **kwargs)
    return decorador

# ------------------ AUTENTICACIÓN (ruta raíz) ------------------
@app.route('/', methods=['GET', 'POST'])
def index():
    if request.method == 'POST':
        correo = request.form.get('txtCorreo')
        password = request.form.get('txtPassword')
        cur = mysql.connection.cursor()
        cur.execute('SELECT * FROM usuarios WHERE correo=%s AND estado="activo"', (correo,))
        account = cur.fetchone()
        if account and check_password_hash(account.get('contraseña', ''), password):
            session['logueado'] = True
            session['id_usuario'] = account['id_usuario']
            session['nombre'] = account['nombre']
            session['rol'] = account.get('rol', 'cliente')
            if session['rol'] == 'administrador':
                return redirect(url_for("admin_dashboard"))
            elif session['rol'] == 'cliente':
                return redirect(url_for("cliente_dashboard"))
            elif session['rol'] == 'empleado':
                return redirect(url_for("empleado_dashboard"))
        else:
            return render_template('index.html', mensaje="Usuario o contraseña incorrectos, o cuenta no activada")
    return render_template('index.html')

app.add_url_rule('/login', endpoint='login', view_func=index, methods=['GET','POST'])

@app.route('/registro')
def registro():
    return render_template('registro.html')

@app.route('/guardar-usuario', methods=["POST"])
def guardar_usuario():
    nombre = request.form['nombre']
    apellido = request.form['apellido']
    telefono = request.form['telefono']
    direccion = request.form['direccion']
    correo = request.form['correo']
    password = request.form['password']
    rol = request.form.get('rol', 'cliente')

    password_hash = generate_password_hash(password)
    token = str(uuid.uuid4())

    cur = mysql.connection.cursor()
    cur.execute("""
        INSERT INTO usuarios(nombre, apellido, telefono, direccion, correo, contraseña, rol, estado, token_activacion)
        VALUES(%s,%s,%s,%s,%s,%s,%s,'inactivo',%s)
    """, (nombre, apellido, telefono, direccion, correo, password_hash, rol, token))
    mysql.connection.commit()

    enlace = url_for('activar_cuenta', token=token, _external=True)
    try:
        msg = Message('Activa tu cuenta', sender=app.config['MAIL_USERNAME'], recipients=[correo])
        msg.body = f'Hola {nombre}, haz clic en el siguiente enlace para activar tu cuenta:\n{enlace}'
        mail.send(msg)
    except Exception as e:
        print("Error enviando correo:", e)

    return render_template('index.html', mensaje="Revisa tu correo para activar tu cuenta")

@app.route('/activar/<token>')
def activar_cuenta(token):
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM usuarios WHERE token_activacion=%s", (token,))
    usuario = cur.fetchone()
    if usuario:
        cur.execute("UPDATE usuarios SET estado='activo', token_activacion=NULL WHERE id_usuario=%s",
                    (usuario['id_usuario'],))
        mysql.connection.commit()
        return "Tu cuenta ha sido activada correctamente. Ya puedes iniciar sesión."
    else:
        return "Token inválido o expirado."

@app.route('/acceso-login', methods=["POST"])
def acceso_login():
    return index()

# ------------------ DASHBOARDS ------------------
@app.route("/admin")
@login_requerido
def admin_dashboard():
    return render_template("admin2.html")

@app.route("/cliente")
@login_requerido
def cliente_dashboard():
    return render_template("admin.html")

@app.route("/empleado")
@login_requerido
def empleado_dashboard():
    return render_template("empleado.html")

# ------------------ PERFIL ------------------
@app.route('/perfil', methods=['GET'])
@login_requerido
def perfil():
    cur = mysql.connection.cursor()
    cur.execute("SELECT nombre, apellido, telefono, direccion, correo FROM usuarios WHERE id_usuario=%s",
                (session['id_usuario'],))
    usuario = cur.fetchone()
    return jsonify(usuario or {})

@app.route('/perfil', methods=['POST'])
@login_requerido
def actualizar_perfil():
    data = request.json
    cur = mysql.connection.cursor()
    cur.execute("""
        UPDATE usuarios 
        SET nombre=%s, apellido=%s, telefono=%s, direccion=%s, correo=%s 
        WHERE id_usuario=%s
    """, (data['nombre'], data['apellido'], data['telefono'], data['direccion'],
          data['correo'], session['id_usuario']))
    mysql.connection.commit()
    return jsonify({'mensaje': 'Perfil actualizado correctamente'})

# ------------------ FUNCIONES AUX: CATEGORIAS ------------------
def obtener_categorias():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT * FROM categorias 
        WHERE nombre_categoria IN ('Bebidas', 'Platillos', 'Adicionales', 'Entradas', 'Acompañamientos')
    """)
    return cur.fetchall()

# ------------------ INVENTARIO y CRUD ------------------
@app.route("/inicioadmin")
@login_requerido
def inicioadmin():
    return render_template("inicioadmin.html")

@app.route("/inventario")
@login_requerido
def inventario():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_producto, p.nombre, p.cantidad, p.descripcion, p.precio, 
               p.imagen, c.nombre_categoria, p.cod_categoria
        FROM productos p
        LEFT JOIN categorias c ON p.cod_categoria = c.id_categoria
    """)
    productos = cur.fetchall()

    cur.execute("""
        SELECT i.id_insumo, i.nombre, i.cantidad, i.precio, i.fecha_vencimiento, i.lote,
               s.nombre_subcategoria, i.subcategoria_id
        FROM insumos i
        LEFT JOIN subcategorias_insumos s ON i.subcategoria_id = s.id_subcategoria
    """)
    insumos = cur.fetchall()

    cur.execute("SELECT * FROM mesas")
    mesas = cur.fetchall()

    categorias = obtener_categorias()
    cur.execute("SELECT * FROM subcategorias_insumos")
    subcategorias = cur.fetchall()

    return render_template("inventario.html",
                           productos=productos,
                           insumos=insumos,
                           mesas=mesas,
                           categorias=categorias,
                           subcategorias=subcategorias)

# Productos CRUD (manteniendo la versión más robusta)
@app.route("/producto/agregar", methods=["GET", "POST"])
@login_requerido
def agregar_producto():
    if request.method == "POST":
        try:
            nombre = request.form["nombre"].strip()
            cantidad = int(request.form["cantidad"])
            descripcion = request.form["descripcion"].strip()
            precio = float(str(request.form["precio"]).replace(",", "."))
            cod_categoria = int(request.form["cod_categoria"])
            imagen = request.form.get("imagen", "").strip()
        except (ValueError, KeyError):
            return "Datos inválidos", 400

        cur = mysql.connection.cursor()
        cur.execute("""
            INSERT INTO productos (nombre, cantidad, descripcion, precio, cod_categoria, imagen)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (nombre, cantidad, descripcion, precio, cod_categoria, imagen))
        mysql.connection.commit()
        return redirect(url_for("inventario"))

    categorias = obtener_categorias()
    return render_template("editar_producto.html", producto=None, categorias=categorias)

@app.route("/producto/editar/<int:id_producto>", methods=["GET", "POST"])
@login_requerido
def editar_producto(id_producto):
    cur = mysql.connection.cursor()
    if request.method == "POST":
        try:
            nombre = request.form["nombre"].strip()
            cantidad = int(request.form["cantidad"])
            descripcion = request.form["descripcion"].strip()
            precio = float(str(request.form["precio"]).replace(",", "."))
            cod_categoria = int(request.form["cod_categoria"])
            imagen = request.form.get("imagen", "").strip()
        except (ValueError, KeyError):
            return "Datos inválidos", 400

        cur.execute("""
            UPDATE productos 
            SET nombre=%s, cantidad=%s, descripcion=%s, precio=%s, cod_categoria=%s, imagen=%s
            WHERE id_producto=%s
        """, (nombre, cantidad, descripcion, precio, cod_categoria, imagen, id_producto))
        mysql.connection.commit()
        return redirect(url_for("inventario"))

    cur.execute("SELECT * FROM productos WHERE id_producto=%s", (id_producto,))
    producto = cur.fetchone()
    categorias = obtener_categorias()
    if not producto:
        return "Producto no encontrado", 404
    return render_template("editar_producto.html", producto=producto, categorias=categorias)

@app.route("/producto/eliminar/<int:id_producto>", methods=["POST"])
@login_requerido
def eliminar_producto(id_producto):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM productos WHERE id_producto=%s", (id_producto,))
    mysql.connection.commit()
    return redirect(url_for("inventario"))

# Insumos CRUD (versión consolidada)
@app.route("/insumo/agregar", methods=["GET", "POST"])
@login_requerido
def agregar_insumo():
    if request.method == "POST":
        try:
            nombre = request.form["nombre"].strip()
            cantidad = int(request.form["cantidad"])
            precio = float(request.form["precio"])
            fecha_vencimiento = request.form.get("fecha_vencimiento") or None
            lote = request.form.get("lote") or None
            subcategoria_id = int(request.form["subcategoria_id"])
        except (ValueError, KeyError):
            return "Datos inválidos", 400

        cur = mysql.connection.cursor()
        cur.execute("""
            INSERT INTO insumos (nombre, cantidad, precio, fecha_vencimiento, lote, subcategoria_id)
            VALUES (%s, %s, %s, %s, %s, %s)
        """, (nombre, cantidad, precio, fecha_vencimiento, lote, subcategoria_id))
        mysql.connection.commit()
        return redirect(url_for("inventario"))

    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM subcategorias_insumos")
    subcategorias = cur.fetchall()
    return render_template("editar_insumo.html", insumo=None, subcategorias=subcategorias)

@app.route("/insumo/editar/<int:id_insumo>", methods=["GET", "POST"])
@login_requerido
def editar_insumo(id_insumo):
    cur = mysql.connection.cursor()
    if request.method == "POST":
        try:
            nombre = request.form["nombre"].strip()
            cantidad = int(request.form["cantidad"])
            precio = float(request.form["precio"])
            fecha_vencimiento = request.form.get("fecha_vencimiento") or None
            lote = request.form.get("lote") or None
            subcategoria_id = int(request.form["subcategoria_id"])
        except (ValueError, KeyError):
            return "Datos inválidos", 400

        cur.execute("""
            UPDATE insumos 
            SET nombre=%s, cantidad=%s, precio=%s, fecha_vencimiento=%s, lote=%s, subcategoria_id=%s
            WHERE id_insumo=%s
        """, (nombre, cantidad, precio, fecha_vencimiento, lote, subcategoria_id, id_insumo))
        mysql.connection.commit()
        return redirect(url_for("inventario"))

    cur.execute("SELECT * FROM insumos WHERE id_insumo=%s", (id_insumo,))
    insumo = cur.fetchone()
    cur.execute("SELECT * FROM subcategorias_insumos")
    subcategorias = cur.fetchall()
    if not insumo:
        return "Insumo no encontrado", 404
    return render_template("editar_insumo.html", insumo=insumo, subcategorias=subcategorias)

@app.route("/insumo/eliminar/<int:id_insumo>", methods=["POST"])
@login_requerido
def eliminar_insumo(id_insumo):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM insumos WHERE id_insumo=%s", (id_insumo,))
    mysql.connection.commit()
    return redirect(url_for("inventario"))

# Mesas CRUD
@app.route("/mesa/agregar", methods=["GET", "POST"])
@login_requerido
def agregar_mesa():
    if request.method == "POST":
        try:
            numero = int(request.form["numero"])
            capacidad = int(request.form["capacidad"])
        except (ValueError, KeyError):
            return "Datos inválidos", 400
        cur = mysql.connection.cursor()
        cur.execute("""
            INSERT INTO mesas (numero, capacidad, estado)
            VALUES (%s, %s, 'Disponible')
        """, (numero, capacidad))
        mysql.connection.commit()
        return redirect(url_for("inventario"))
    return render_template("editar_mesa.html", mesa=None)

@app.route("/mesa/cambiar_estado/<int:id_mesa>")
@login_requerido
def cambiar_estado(id_mesa):
    cur = mysql.connection.cursor()
    cur.execute("SELECT estado FROM mesas WHERE id_mesa=%s", (id_mesa,))
    mesa = cur.fetchone()
    if not mesa:
        return "Mesa no encontrada", 404
    nuevo_estado = "Disponible" if mesa["estado"] == "No disponible" else "No disponible"
    cur.execute("UPDATE mesas SET estado=%s WHERE id_mesa=%s", (nuevo_estado, id_mesa))
    mysql.connection.commit()
    return redirect(url_for("inventario"))

@app.route("/mesa/eliminar/<int:id_mesa>", methods=["POST"])
@login_requerido
def eliminar_mesa(id_mesa):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM mesas WHERE id_mesa=%s", (id_mesa,))
    mysql.connection.commit()
    return redirect(url_for("inventario"))

@app.route("/confirmar_eliminacion/<string:tipo>/<int:item_id>")
@login_requerido
def confirmar_eliminacion(tipo, item_id):
    if tipo == "producto":
        url_elim = url_for("eliminar_producto", id_producto=item_id)
    elif tipo == "insumo":
        url_elim = url_for("eliminar_insumo", id_insumo=item_id)
    elif tipo == "mesa":
        url_elim = url_for("eliminar_mesa", id_mesa=item_id)
    else:
        return "Tipo no válido", 400
    return render_template("eliminar.html", tipo=tipo, item_id=item_id, url=url_elim)

# ------------------ ASIGNAR ROL / USUARIOS ------------------
@app.route("/asignarol", methods=["GET", "POST"])
@login_requerido
def asignarol():
    if request.method == "POST":
        user_id = request.form["id_usuario"]
        nuevo_rol = request.form["rol"]
        nuevo_estado = request.form["estado"]
        cur = mysql.connection.cursor()
        cur.execute("""
            UPDATE usuarios 
            SET rol = %s, estado = %s 
            WHERE id_usuario = %s
        """, (nuevo_rol, nuevo_estado, user_id))
        mysql.connection.commit()
        return redirect(url_for("asignarol"))
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM usuarios")
    usuarios = cur.fetchall()
    return render_template("asignarol.html", usuarios=usuarios)

@app.route("/usuario/cambiar_estado/<int:id_usuario>/<string:nuevo_estado>")
@login_requerido
def cambiar_estado_usuario(id_usuario, nuevo_estado):
    cur = mysql.connection.cursor()
    cur.execute("UPDATE usuarios SET estado = %s WHERE id_usuario = %s", (nuevo_estado, id_usuario))
    mysql.connection.commit()
    return redirect(url_for("asignarol"))

@app.route("/usuario/cambiar_rol/<int:id_usuario>/<string:nuevo_rol>")
@login_requerido
def cambiar_rol_usuario(id_usuario, nuevo_rol):
    cur = mysql.connection.cursor()
    cur.execute("UPDATE usuarios SET rol = %s WHERE id_usuario = %s", (nuevo_rol, id_usuario))
    mysql.connection.commit()
    return redirect(url_for("asignarol"))

# ------------------ CONSULTAS Y REPORTES ------------------
@app.route("/consultar_reservas")
@login_requerido
def consultar_reservas():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT id_reserva, fecha, hora, cant_personas, estado, cod_mesa, telefono, id_usuario
        FROM reservas
        ORDER BY fecha ASC, hora ASC
    """)
    reservas = cur.fetchall()
    return render_template("consultar_reservas.html", reservas=reservas)

@app.route("/consultaVentas")
@login_requerido
def consultaVentas():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'restaurante' AND p.estado IN ('entregado','cancelado')
        ORDER BY p.fecha DESC, p.hora DESC
    """)
    pedidos_restaurante = cur.fetchall()

    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'domicilio' AND p.estado IN ('entregado','cancelado')
        ORDER BY p.fecha DESC, p.hora DESC
    """)
    pedidos_domicilio = cur.fetchall()

    return render_template("consultaVentas.html",
                           pedidos_restaurante=pedidos_restaurante,
                           pedidos_domicilio=pedidos_domicilio)

@app.route("/consulta_P")
@login_requerido
def consulta_P():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_producto, p.nombre, p.cantidad, p.descripcion, p.precio, 
               p.imagen, c.nombre_categoria
        FROM productos p
        LEFT JOIN categorias c ON p.cod_categoria = c.id_categoria
        ORDER BY p.nombre ASC
    """)
    productos = cur.fetchall()
    return render_template("consulta_P.html", productos=productos)

@app.route("/consulta_Y")
@login_requerido
def consulta_Y():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT i.id_insumo, i.nombre, i.cantidad, i.precio, i.fecha_vencimiento, i.lote,
               s.nombre_subcategoria
        FROM insumos i
        LEFT JOIN subcategorias_insumos s ON i.subcategoria_id = s.id_subcategoria
        ORDER BY i.nombre ASC
    """)
    insumos = cur.fetchall()
    return render_template("consulta_Y.html", insumos=insumos)

# ------------------ REPORTES (pantalla / pdf / excel) ------------------
@app.route("/reportes")
@login_requerido
def reportes():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'restaurante'
    """)
    pedidos_restaurante = cur.fetchall()

    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'domicilio'
    """)
    pedidos_domicilio = cur.fetchall()

    cur.execute("SELECT * FROM vista_reservas_mesas")
    reservas = cur.fetchall() or []

    cur.execute("SELECT * FROM vista_insumos_stock_bajo")
    stock_bajo = cur.fetchall() or []

    return render_template("reportes.html",
                           pedidos_restaurante=pedidos_restaurante or [],
                           pedidos_domicilio=pedidos_domicilio or [],
                           reservas=reservas,
                           stock_bajo=stock_bajo)

@app.route("/reportes/pdf")
@login_requerido
def reportes_pdf():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'restaurante'
    """)
    pedidos_restaurante = cur.fetchall()

    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'domicilio'
    """)
    pedidos_domicilio = cur.fetchall()

    cur.execute("SELECT * FROM vista_reservas_mesas")
    reservas = cur.fetchall()

    cur.execute("SELECT * FROM insumos WHERE cantidad < 5")
    inventario = cur.fetchall()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    elements = []
    styles = getSampleStyleSheet()

    elements.append(Paragraph("Pedidos en Restaurante", styles['Heading2']))
    data = [["ID", "Cliente", "Fecha", "Hora", "Total", "Estado"]]
    if pedidos_restaurante:
        for p in pedidos_restaurante:
            data.append([p['id_pedido'], f"{p['nombre']} {p['apellido']}", str(p['fecha']), str(p['hora']), f"${p['total']:.2f}", p['estado']])
    else:
        data.append(["-", "No hay pedidos en restaurante", "-", "-", "-", "-"])
    elements.append(Table(data))
    elements.append(Spacer(1, 12))

    elements.append(Paragraph("Pedidos a Domicilio", styles['Heading2']))
    data = [["ID", "Cliente", "Fecha", "Hora", "Total", "Estado"]]
    if pedidos_domicilio:
        for p in pedidos_domicilio:
            data.append([p['id_pedido'], f"{p['nombre']} {p['apellido']}", str(p['fecha']), str(p['hora']), f"${p['total']:.2f}", p['estado']])
    else:
        data.append(["-", "No hay pedidos a domicilio", "-", "-", "-", "-"])
    elements.append(Table(data))
    elements.append(Spacer(1, 12))

    elements.append(Paragraph("Reservas", styles['Heading2']))
    data = [["ID", "Fecha", "Hora", "Personas", "Estado", "Mesa", "Capacidad"]]
    if reservas:
        for r in reservas:
            data.append([r['id_reserva'], str(r['fecha']), str(r['hora']), r['cant_personas'], r['estado'], r.get('mesa'), r.get('capacidad')])
    else:
        data.append(["-", "No hay reservas registradas", "-", "-", "-", "-", "-"])
    elements.append(Table(data))
    elements.append(Spacer(1, 12))

    elements.append(Paragraph("Inventario Bajo", styles['Heading2']))
    data = [["ID Insumo", "Nombre", "Cantidad", "Precio"]]
    if inventario:
        for i in inventario:
            data.append([i['id_insumo'], i['nombre'], i['cantidad'], f"${i['precio']:.2f}"])
    else:
        data.append(["-", "No hay insumos con stock bajo", "-", "-"])
    elements.append(Table(data))

    doc.build(elements)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name="reporte_general.pdf", mimetype="application/pdf")

@app.route("/reportes/excel")
@login_requerido
def reportes_excel():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'restaurante'
    """)
    pedidos_restaurante = cur.fetchall()

    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        WHERE p.tipo_entrega = 'domicilio'
    """)
    pedidos_domicilio = cur.fetchall()

    cur.execute("SELECT * FROM vista_reservas_mesas")
    reservas = cur.fetchall()

    cur.execute("SELECT * FROM insumos WHERE cantidad < 5")
    inventario = cur.fetchall()

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Pedidos Restaurante"
    ws.append(["ID", "Cliente", "Fecha", "Hora", "Total", "Estado"])
    if pedidos_restaurante:
        for p in pedidos_restaurante:
            ws.append([p['id_pedido'], f"{p['nombre']} {p['apellido']}", str(p['fecha']), str(p['hora']), p['total'], p['estado']])
    else:
        ws.append(["-", "No hay pedidos en restaurante", "-", "-", "-", "-"])

    ws = wb.create_sheet("Pedidos Domicilio")
    ws.append(["ID", "Cliente", "Fecha", "Hora", "Total", "Estado"])
    if pedidos_domicilio:
        for p in pedidos_domicilio:
            ws.append([p['id_pedido'], f"{p['nombre']} {p['apellido']}", str(p['fecha']), str(p['hora']), p['total'], p['estado']])
    else:
        ws.append(["-", "No hay pedidos a domicilio", "-", "-", "-", "-"])

    ws = wb.create_sheet("Reservas")
    ws.append(["ID Reserva", "Fecha", "Hora", "Personas", "Estado", "Mesa", "Capacidad"])
    if reservas:
        for r in reservas:
            ws.append([r['id_reserva'], str(r['fecha']), str(r['hora']), r['cant_personas'], r['estado'], r.get('mesa'), r.get('capacidad')])
    else:
        ws.append(["-", "No hay reservas registradas", "-", "-", "-", "-", "-"])

    ws = wb.create_sheet("Inventario Bajo")
    ws.append(["ID Insumo", "Nombre", "Cantidad", "Precio"])
    if inventario:
        for i in inventario:
            ws.append([i['id_insumo'], i['nombre'], i['cantidad'], i['precio']])
    else:
        ws.append(["-", "No hay insumos con stock bajo", "-", "-"])

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)
    return send_file(buffer, as_attachment=True, download_name="reporte_general.xlsx", mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

# ------------------ ADMIN: PEDIDOS ------------------
@app.route("/admin/pedidos")
@login_requerido
def admin_pedidos():
    if session.get("rol") != "administrador":
        flash("Acceso denegado", "danger")
        return redirect(url_for("index"))

    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_pedido, u.nombre, u.apellido, p.fecha, p.hora, p.total, p.estado, p.tipo_entrega, p.cod_mesa
        FROM pedidos p
        LEFT JOIN usuarios u ON p.cod_usuario = u.id_usuario
        ORDER BY p.fecha DESC, p.hora DESC
    """)
    pedidos = cur.fetchall()

    return render_template("admin_pedidos.html", pedidos=pedidos)

@app.route("/admin/pedidos/cambiar_estado/<int:id_pedido>/<string:nuevo_estado>")
@login_requerido
def cambiar_estado_pedido(id_pedido, nuevo_estado):
    if session.get("rol") != "administrador":
        flash("Acceso denegado", "danger")
        return redirect(url_for("index"))

    cur = mysql.connection.cursor()
    cur.execute("UPDATE pedidos SET estado=%s WHERE id_pedido=%s", (nuevo_estado, id_pedido))
    mysql.connection.commit()
    flash(f"Estado del pedido {id_pedido} cambiado a {nuevo_estado}", "success")
    return redirect(url_for("admin_pedidos"))

# ------------------ RUTAS CLIENTE (fusionadas) ------------------
@app.route("/cliente/reservar", methods=["GET", "POST"])
@login_requerido
def cliente_reservar():
    # Fusionada: soporta reserva con id_mesa (versión Andrés) y estructura ampliada (versión equipo)
    if request.method == "POST":
        nombre = request.form.get("nombre") or None
        documento = request.form.get("documento") or None
        fecha = request.form.get("fecha")
        hora = request.form.get("hora")
        cant_personas = int(request.form.get("cant_personas", 1))
        tipo_evento = request.form.get("tipo_evento")
        comentarios = request.form.get("comentarios")
        telefono = request.form.get("telefono")
        id_mesa = request.form.get("id_mesa") or None

        # Validar fecha/hora (equipo)
        try:
            fecha_reserva = datetime.strptime(fecha, "%Y-%m-%d").date()
            hoy = datetime.now().date()
            if fecha_reserva < hoy:
                flash("❌ No puedes reservar en una fecha pasada.", "error")
                return redirect(url_for("cliente_reservar"))
            if fecha_reserva == hoy:
                hora_actual = datetime.now().time()
                hora_reserva = datetime.strptime(hora, "%H:%M").time()
                if hora_reserva < hora_actual:
                    flash("❌ No puedes reservar en una hora pasada.", "error")
                    return redirect(url_for("cliente_reservar"))
        except Exception:
            # si falla el parse, dejamos que la BD lo maneje o devolvemos error simple
            pass

        cur = mysql.connection.cursor()
        cur.execute("""
            INSERT INTO reservas (nombre, documento, fecha, hora, cant_personas, tipo_evento, comentarios, estado, telefono, id_usuario, cod_mesa)
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'pendiente', %s, %s, %s)
        """, (nombre, documento, fecha, hora, cant_personas, tipo_evento, comentarios, telefono, session.get("id_usuario"), id_mesa))
        mysql.connection.commit()

        flash("Reserva registrada correctamente. Espera confirmación.", "success")
        return redirect(url_for("cliente_dashboard"))

    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM mesas WHERE estado='Disponible'")
    mesas = cur.fetchall()
    return render_template("cliente_reservar.html", mesas=mesas)
# Alias para compatibilidad con templates antiguos

# Alias para compatibilidad con templates antiguos
app.add_url_rule('/cliente/reservar', endpoint='cliente_reservar_form', view_func=cliente_reservar, methods=['GET', 'POST'])


@app.route("/cliente/productos")
@login_requerido
def cliente_productos():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT p.id_producto, p.nombre, p.descripcion, p.precio, p.imagen, c.nombre_categoria
        FROM productos p
        LEFT JOIN categorias c ON p.cod_categoria = c.id_categoria
        ORDER BY p.nombre ASC
    """)
    productos = cur.fetchall()
    return render_template("cliente_productos.html", productos=productos)

@app.route("/carrito/agregar/<int:id_producto>", methods=["POST"])
@login_requerido
def agregar_carrito(id_producto):
    cantidad = int(request.form.get("cantidad", 1))
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM productos WHERE id_producto=%s", (id_producto,))
    producto = cur.fetchone()
    if not producto:
        return "Producto no encontrado", 404

    if "carrito" not in session:
        session["carrito"] = []

    carrito = session["carrito"]
    for item in carrito:
        if item["id_producto"] == id_producto:
            item["cantidad"] += cantidad
            break
    else:
        carrito.append({
            "id_producto": id_producto,
            "nombre": producto["nombre"],
            "precio": producto["precio"],
            "cantidad": cantidad
        })

    session["carrito"] = carrito
    flash("Producto agregado al carrito", "success")
    return redirect(url_for("cliente_productos"))

@app.route("/carrito", endpoint="cliente_carrito")
@login_requerido
def ver_carrito():
    carrito = session.get("carrito", [])
    total = sum(item["precio"] * item["cantidad"] for item in carrito)

    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM mesas WHERE estado='Disponible'")
    mesas = cur.fetchall()

    # añadido: traer acompañamientos (si existe la categoría)
    try:
        cur.execute("""
            SELECT id_producto, nombre, precio, imagen
            FROM productos
            WHERE cod_categoria = (
                SELECT id_categoria FROM categorias WHERE nombre_categoria = 'Acompañamientos' LIMIT 1
            )
        """)
        acompanamientos = cur.fetchall()
    except Exception:
        acompanamientos = []

    return render_template("cliente_carrito.html", carrito=carrito, total=total, mesas=mesas, acompanamientos=acompanamientos)

@app.route("/pedido/confirmar", methods=["POST"])
@login_requerido
def hacer_pedido():
    carrito = session.get("carrito", [])
    if not carrito:
        flash("El carrito está vacío", "warning")
        return redirect(url_for("cliente_productos"))

    total = sum(item["precio"] * item["cantidad"] for item in carrito)

    # Soporte para acompañamientos seleccionados (equipo)
    acompanamientos_ids = request.form.getlist("acompanamientos")
    if acompanamientos_ids:
        cur = mysql.connection.cursor()
        formato = ','.join(['%s'] * len(acompanamientos_ids))
        cur.execute(f"SELECT SUM(precio) as total_acomp FROM productos WHERE id_producto IN ({formato})", acompanamientos_ids)
        total_acomp = cur.fetchone().get("total_acomp") or 0
        total += total_acomp

    tipo_entrega = request.form.get("tipo_entrega", "mesa")
    metodo_pago = request.form.get("metodo_pago", "efectivo")
    cod_mesa = request.form.get("cod_mesa") if tipo_entrega in ("mesa","restaurante") else None

    direccion = None
    telefono = None
    if tipo_entrega == "domicilio":
        direccion = request.form.get("direccion")
        telefono = request.form.get("telefono_envio")

    cur = mysql.connection.cursor()
    cur.execute("""
        INSERT INTO pedidos (cod_usuario, fecha, hora, total, estado, tipo_entrega, metodo_pago, cod_mesa, direccion, telefono)
        VALUES (%s, CURDATE(), CURTIME(), %s, 'pendiente', %s, %s, %s, %s, %s)
    """, (session["id_usuario"], total, tipo_entrega, metodo_pago, cod_mesa, direccion, telefono))
    id_pedido = cur.lastrowid

    for item in carrito:
        cur.execute("""
            INSERT INTO detalle_pedido (cod_pedido, cod_producto, cantidad, precio_unitario)
            VALUES (%s, %s, %s, %s)
        """, (id_pedido, item["id_producto"], item["cantidad"], item["precio"]))

    # Insertar acompañamientos como items individuales si aplican
    if acompanamientos_ids:
        for id_acomp in acompanamientos_ids:
            cur.execute("""
                INSERT INTO detalle_pedido (cod_pedido, cod_producto, cantidad, precio_unitario)
                SELECT %s, id_producto, 1, precio FROM productos WHERE id_producto = %s
            """, (id_pedido, id_acomp))

    mysql.connection.commit()
    session.pop("carrito", None)
    flash("Pedido registrado correctamente", "success")
    return redirect(url_for("cliente_dashboard"))

@app.route("/carrito/eliminar/<int:id_producto>")
@login_requerido
def eliminar_carrito(id_producto):
    carrito = session.get("carrito", [])
    nuevo_carrito = [item for item in carrito if item["id_producto"] != id_producto]
    session["carrito"] = nuevo_carrito
    flash("Producto eliminado del carrito", "success")
    return redirect(url_for("cliente_carrito"))

# ------------------ OLVIDÉ CONTRASEÑA ------------------
@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = request.form['email']

        cur = mysql.connection.cursor()
        cur.execute("SELECT * FROM usuarios WHERE correo = %s", (email,))
        user = cur.fetchone()

        if user:
            token = serializer.dumps(email, salt='password-reset-salt')
            reset_link = url_for('reset_password', token=token, _external=True)

            msg = Message('Restablecer contraseña', sender=app.config['MAIL_USERNAME'], recipients=[email])
            msg.body = f"""Hola,

Para restablecer tu contraseña, haz clic en el siguiente enlace (válido por 15 minutos):

{reset_link}

Si no solicitaste este cambio, ignora este mensaje."""
            mail.send(msg)

            flash('✅ Correo enviado con éxito. Revisa tu bandeja de entrada.', 'success')
        else:
            flash('❌ Correo no encontrado. Verifica e inténtalo de nuevo.', 'danger')

        return redirect(url_for('forgot_password'))

    return render_template('forgot_password.html')

@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password(token):
    try:
        email = serializer.loads(token, salt='password-reset-salt', max_age=900)
    except SignatureExpired:
        flash('El enlace ha expirado. Solicita uno nuevo.', 'danger')
        return redirect(url_for('forgot_password'))
    except BadSignature:
        flash('El enlace es inválido.', 'danger')
        return redirect(url_for('forgot_password'))

    if request.method == 'POST':
        password1 = request.form['password1']
        password2 = request.form['password2']

        if password1 != password2:
            flash('Las contraseñas no coinciden.', 'danger')
            return redirect(request.url)

        hashed = generate_password_hash(password1)
        cur = mysql.connection.cursor()
        cur.execute("UPDATE usuarios SET contraseña = %s WHERE correo = %s", (hashed, email))
        mysql.connection.commit()

        flash('Tu contraseña ha sido restablecida con éxito. Ahora puedes iniciar sesión.', 'success')
        return redirect(url_for('login'))

    return render_template('reset_password.html')

# ------------------ LOGOUT ------------------
@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

# ------------------ EMPLEADO / MÓDULOS ADICIONALES del equipo ------------------
@app.route("/registrar_empleado")
@login_requerido
def registrar_empleado():
    cur = mysql.connection.cursor()
    cur.execute("SELECT id_categoria_em, nombre_categoria FROM categorias_empleados")
    categorias = cur.fetchall()
    cur.execute("""
        SELECT p.id_producto_em, p.nombre, p.precio, p.descripcion, c.nombre_categoria
        FROM productos_empleados p
        JOIN categorias_empleados c ON p.id_categoria_em = c.id_categoria_em
    """)
    productos = cur.fetchall()
    return render_template("registrar_empleado.html", productos=productos, categorias=categorias)

@app.route("/agregar_categoria", methods=["POST"])
@login_requerido
def agregar_categoria():
    nombre_categoria = request.form["nombre_categoria"]
    cur = mysql.connection.cursor()
    cur.execute("INSERT INTO categorias_empleados (nombre_categoria) VALUES (%s)", (nombre_categoria,))
    mysql.connection.commit()
    return redirect(url_for("registrar_empleado"))

@app.route("/editar_categoria/<int:id_categoria_em>", methods=["POST"])
@login_requerido
def editar_categoria(id_categoria_em):
    nombre_categoria = request.form["nombre_categoria"]
    cur = mysql.connection.cursor()
    cur.execute("UPDATE categorias_empleados SET nombre_categoria=%s WHERE id_categoria_em=%s", (nombre_categoria, id_categoria_em))
    mysql.connection.commit()
    return redirect(url_for("registrar_empleado"))

@app.route("/eliminar_categoria/<int:id_categoria_em>")
@login_requerido
def eliminar_categoria(id_categoria_em):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM categorias_empleados WHERE id_categoria_em = %s", (id_categoria_em,))
    mysql.connection.commit()
    return redirect(url_for("registrar_empleado"))

@app.route("/agregar_producto_em", methods=["POST"])
@login_requerido
def agregar_producto_empleado():
    nombre = request.form["nombre"]
    precio = request.form["precio"]
    descripcion = request.form["descripcion"]
    id_categoria_em = request.form["id_categoria_em"]

    cur = mysql.connection.cursor()
    cur.execute("SELECT id_categoria_em FROM categorias_empleados WHERE id_categoria_em = %s", (id_categoria_em,))
    categoria = cur.fetchone()
    if not categoria:
        return "Error: La categoría no existe", 400

    cur.execute("""
        INSERT INTO productos_empleados (nombre, precio, descripcion, id_categoria_em)
        VALUES (%s, %s, %s, %s)
    """, (nombre, precio, descripcion, id_categoria_em))
    mysql.connection.commit()
    return redirect(url_for("registrar_empleado"))

@app.route("/editar_producto_em/<int:id_producto_em>", methods=["POST"])
@login_requerido
def editar_producto_empleado(id_producto_em):
    nombre = request.form["nombre"]
    precio = request.form["precio"]
    descripcion = request.form["descripcion"]
    id_categoria_em = request.form["id_categoria_em"]

    cur = mysql.connection.cursor()
    cur.execute("""
        UPDATE productos_empleados
        SET nombre=%s, precio=%s, descripcion=%s, id_categoria_em=%s
        WHERE id_producto_em=%s
    """, (nombre, precio, descripcion, id_categoria_em, id_producto_em))
    mysql.connection.commit()
    return redirect(url_for("registrar_empleado"))

@app.route("/eliminar_producto_em/<int:id_producto_em>")
@login_requerido
def eliminar_producto_empleado(id_producto_em):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM productos_empleados WHERE id_producto_em = %s", (id_producto_em,))
    mysql.connection.commit()
    return redirect(url_for("registrar_empleado"))

@app.route("/calculadora")
@login_requerido
def calculadora():
    cur = mysql.connection.cursor()
    cur.execute("SELECT * FROM categorias_empleados")
    categorias = cur.fetchall()
    cur.execute("SELECT * FROM productos_empleados")
    productos = cur.fetchall()
    return render_template("calculadora.html", categorias=categorias, productos=productos)

@app.route('/registrar_pago_restaurante', methods=['POST'])
@login_requerido
def registrar_pago_restaurante():
    try:
        id_mesa = request.form.get('id_mesa')
        total = float(request.form.get('total', 0))
        dinero_cliente = float(request.form.get('dinero_cliente', 0))
        productos_json = request.form.get('productos', '[]')
        productos = json.loads(productos_json)

        fecha = datetime.now().date()
        hora = datetime.now().strftime("%H:%M:%S")

        if not id_mesa or total <= 0 or len(productos) == 0:
            flash("Datos de la orden incompletos.", "error")
            return redirect(url_for('mesas_empleado'))

        cur = mysql.connection.cursor()
        cur.execute("""
            INSERT INTO pagos_restaurante (id_mesa, fecha, hora, total)
            VALUES (%s, %s, %s, %s)
        """, (id_mesa, fecha, hora, total))
        id_pago_restaurante = cur.lastrowid

        for p in productos:
            cur.execute("""
                INSERT INTO detalle_pedido_restaurante 
                (id_pago_restaurante, id_producto_em, cantidad, precio_unitario)
                VALUES (%s, %s, %s, %s)
            """, (
                id_pago_restaurante,
                p['id_producto_em'],
                p['cantidad'],
                p['precio']
            ))

        mysql.connection.commit()
        flash("✅ Pago registrado correctamente.", "success")
        return redirect(url_for('mesas_empleado'))

    except Exception as e:
        print("Error MySQL:", e)
        flash(f"Error al registrar el pago: {e}", "error")
        return redirect(url_for('mesas_empleado'))

@app.route("/historial_pagos_restaurante", methods=["GET"])
@login_requerido
def historial_pagos_restaurante():
    cur = mysql.connection.cursor()
    query = request.args.get("query", "").strip()
    if query:
        cur.execute("""
            SELECT * FROM pagos_restaurante
            WHERE CAST(id_pago_restaurante AS CHAR) LIKE %s
               OR DATE_FORMAT(fecha, '%%Y-%%m-%%d') LIKE %s
               OR hora LIKE %s
            ORDER BY fecha DESC, hora DESC
        """, (f"%{query}%", f"%{query}%", f"%{query}%"))
    else:
        cur.execute("SELECT * FROM pagos_restaurante ORDER BY fecha DESC, hora DESC")
    pagos = cur.fetchall()
    historial = []
    for pago in pagos:
        cur.execute("""
            SELECT d.*, p.nombre
            FROM detalle_pedido_restaurante d
            JOIN productos_empleados p ON d.id_producto_em = p.id_producto_em
            WHERE d.id_pago_restaurante = %s
        """, (pago["id_pago_restaurante"],))
        detalles = cur.fetchall()
        pago["detalles"] = detalles
        historial.append(pago)
    return render_template("historial_pagos_restaurante.html", historial=historial)

@app.route('/mesas_empleado')
@login_requerido
def mesas_empleado():
    return render_template('mesas_empleado.html')

@app.route('/orden/<int:mesa_id>', methods=['GET', 'POST'])
@login_requerido
def orden_mesa(mesa_id):
    cur = mysql.connection.cursor()
    if request.method == 'POST':
        productos_seleccionados = request.form.getlist('producto')
        total = request.form.get('total', 0)
        if not productos_seleccionados:
            flash("Por favor, selecciona al menos un producto para realizar el pedido.", "error")
            return redirect(url_for('orden_mesa', mesa_id=mesa_id))
        # calcular total si no fue enviado
        if total == '0' or total == '':
            total_calculado = 0
            for producto_id in productos_seleccionados:
                cur.execute("SELECT precio FROM productos_empleados WHERE id_producto_em = %s", (producto_id,))
                producto = cur.fetchone()
                if producto:
                    total_calculado += float(producto.get('precio', 0))
            total = total_calculado
        cur2 = mysql.connection.cursor()
        cur2.execute("""
            INSERT INTO pagos_restaurante (id_mesa, fecha, hora, total)
            VALUES (%s, CURDATE(), CURTIME(), %s)
        """, (mesa_id, total))
        mysql.connection.commit()
        cur2.close()
        flash("Pedido realizado con éxito. El pago se ha registrado correctamente.", "success")
        return redirect(url_for('mesas_empleado'))
    cur.execute("SELECT * FROM categorias_empleados")
    categorias = cur.fetchall()
    cur.execute("SELECT * FROM productos_empleados")
    productos = cur.fetchall()
    return render_template('calculadora.html', mesa=mesa_id, categorias=categorias, productos=productos)

# -------------------- RESERVAS (empleado) --------------------
@app.route("/agregar_reserva", methods=["POST"])
@login_requerido
def agregar_reserva():
    fecha = request.form["fecha"]
    cur = mysql.connection.cursor()
    cur.execute("SELECT COUNT(*) AS total FROM reservas WHERE fecha = %s", (fecha,))
    result = cur.fetchone()
    count = result.get('total') if result else 0
    if count > 0:
        flash("Ya existe una reserva para esta fecha. Solo se permite una por día.", "error")
        return redirect(url_for("reservas_empleado"))
    nombre = request.form["nombre"]
    documento = request.form["documento"]
    telefono = request.form["telefono"]
    hora = request.form["hora"]
    cant_personas = request.form["cant_personas"]
    tipo_evento = request.form["tipo_evento"]
    comentarios = request.form.get("comentarios", "")
    id_usuario = request.form.get("id_usuario") or session.get("id_usuario")
    estado = request.form.get("estado", "Pendiente")
    cur.execute("SELECT id_usuario FROM usuarios WHERE id_usuario = %s", (id_usuario,))
    usuario = cur.fetchone()
    if not usuario:
        flash("⚠️ El ID de usuario ingresado no existe. Por favor ingresa un ID válido.", "error")
        return redirect(url_for("reservas_empleado"))
    try:
        cur.execute("""
            INSERT INTO reservas (
                nombre, documento, telefono, fecha, hora,
                cant_personas, tipo_evento, comentarios, id_usuario, estado
            ) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """, (nombre, documento, telefono, fecha, hora, cant_personas, tipo_evento, comentarios, id_usuario, estado))
        mysql.connection.commit()
        flash("Reserva agregada exitosamente.", "success")
    except Exception as e:
        mysql.connection.rollback()
        flash(f"Ocurrió un error: {e}", "error")
    return redirect(url_for("reservas_empleado"))

@app.route("/editar_reserva/<int:id_reserva>", methods=["POST"])
@login_requerido
def editar_reserva(id_reserva):
    nueva_fecha = request.form["fecha"]
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT COUNT(*) AS total FROM reservas
        WHERE fecha = %s AND id_reserva != %s
    """, (nueva_fecha, id_reserva))
    count = cur.fetchone().get("total", 0)
    if count > 0:
        flash("Ya existe una reserva para esta fecha. Solo se permite una por día.", "error")
        return redirect(url_for("reservas_empleado"))
    nombre = request.form["nombre"]
    documento = request.form["documento"]
    telefono = request.form["telefono"]
    hora = request.form["hora"]
    cant_personas = request.form["cant_personas"]
    tipo_evento = request.form["tipo_evento"]
    comentarios = request.form["comentarios"]
    id_usuario = request.form.get("id_usuario") or session.get("id_usuario")
    estado = request.form.get("estado", "Pendiente")
    cur.execute("""
        UPDATE reservas SET
            nombre=%s,
            documento=%s,
            telefono=%s,
            fecha=%s,
            hora=%s,
            cant_personas=%s,
            tipo_evento=%s,
            comentarios=%s,
            id_usuario=%s,
            estado=%s
        WHERE id_reserva=%s
    """, (nombre, documento, telefono, nueva_fecha, hora, cant_personas, tipo_evento, comentarios, id_usuario, estado, id_reserva))
    mysql.connection.commit()
    flash("Reserva editada exitosamente.", "success")
    return redirect(url_for("reservas_empleado"))

@app.route('/eliminar_reserva/<int:id_reserva>', methods=['POST'])
@login_requerido
def eliminar_reserva(id_reserva):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM reservas WHERE id_reserva = %s", (id_reserva,))
    mysql.connection.commit()
    flash("Reserva eliminada correctamente.", "success")
    return redirect(url_for('reservas_empleado'))

@app.route("/reservas_empleado")
@login_requerido
def reservas_empleado():
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT * FROM reservas
        WHERE estado IN ('Pendiente', 'Confirmada', 'Pendiente')
        ORDER BY fecha DESC, hora DESC
    """)
    reservas = cur.fetchall()
    today = datetime.today().strftime('%Y-%m-%d')
    return render_template("reservas_empleado.html", reservas=reservas, today=today)

@app.route("/cambiar_estado_reserva_em/<int:id_reserva>", methods=["POST"])
@login_requerido
def cambiar_estado_reserva_em(id_reserva):
    nuevo_estado = request.form.get("nuevo_estado")
    if nuevo_estado not in ["Confirmada", "Completada", "Cancelada"]:
        return jsonify({"error": "Estado no válido"}), 400
    try:
        cur = mysql.connection.cursor()
        cur.execute("UPDATE reservas SET estado = %s WHERE id_reserva = %s", (nuevo_estado, id_reserva))
        mysql.connection.commit()
        return jsonify({"message": f"Estado actualizado a {nuevo_estado}."}), 200
    except Exception as e:
        print(f"Error al actualizar estado: {e}")
        return jsonify({"error": "Error interno del servidor"}), 500

@app.route("/buscar_reservas", methods=["GET"])
@login_requerido
def buscar_reservas():
    search_query = request.args.get("search_query", "").strip()
    cur = mysql.connection.cursor()
    if search_query:
        like_query = f"%{search_query}%"
        cur.execute("""
            SELECT * FROM reservas
            WHERE estado IN ('Pendiente', 'Confirmada')
            AND (nombre LIKE %s OR documento LIKE %s OR telefono LIKE %s)
            ORDER BY fecha, hora
        """, (like_query, like_query, like_query))
    else:
        cur.execute("""
            SELECT * FROM reservas
            WHERE estado IN ('Pendiente', 'Confirmada')
            ORDER BY fecha, hora
        """)
    reservas = cur.fetchall()
    today = datetime.today().strftime('%Y-%m-%d')
    return render_template("reservas_empleado.html", reservas=reservas, today=today)

@app.route("/historial_reservas_em")
@login_requerido
def historial_reservas_em():
    query = request.args.get("query", "").strip()
    cur = mysql.connection.cursor()
    if query:
        like_query = f"%{query}%"
        cur.execute("""
            SELECT * FROM reservas
            WHERE estado = 'Completada' AND (
                nombre LIKE %s OR telefono LIKE %s OR documento LIKE %s
            )
            ORDER BY fecha DESC, hora DESC
        """, (like_query, like_query, like_query))
    else:
        cur.execute("""
            SELECT * FROM reservas
            WHERE estado = 'Completada'
            ORDER BY fecha DESC, hora DESC
        """)
    historial = cur.fetchall()
    return render_template("historial_reservas_em.html", historial=historial)

# -------------------- ORDENES / EMPLEADO --------------------
@app.route('/ordenes_empleado')
@login_requerido
def ordenes_empleado():
    cur = mysql.connection.cursor(DictCursor)
    cur.execute("SELECT * FROM pedidos ORDER BY fecha, hora")
    ordenes = cur.fetchall()
    return render_template("ordenes_empleado.html", ordenes=ordenes)

@app.route("/eliminar_orden/<int:id_pedido>")
@login_requerido
def eliminar_orden(id_pedido):
    cur = mysql.connection.cursor()
    cur.execute("DELETE FROM pedidos WHERE id_pedido = %s", (id_pedido,))
    mysql.connection.commit()
    return redirect(url_for("ordenes_empleado"))

@app.route('/actualizar_estado/<int:id_pedido>', methods=['POST'])
@login_requerido
def actualizar_estado(id_pedido):
    data = request.get_json()
    nuevo_estado = data.get("estado")
    cursor = mysql.connection.cursor()
    cursor.execute("UPDATE pedidos SET estado=%s WHERE id_pedido=%s", (nuevo_estado, id_pedido))
    mysql.connection.commit()
    return jsonify({"success": True, "id_pedido": id_pedido, "nuevo_estado": nuevo_estado})

# -------------------- API / UTIL --------------------
@app.route("/get_categorias")
@login_requerido
def get_categorias():
    cur = mysql.connection.cursor()
    cur.execute("SELECT id_categoria, nombre_categoria FROM categorias")
    categorias = cur.fetchall()
    return jsonify(categorias)

@app.route("/get_productos/<int:id_categoria>")
@login_requerido
def get_productos(id_categoria):
    cur = mysql.connection.cursor()
    cur.execute("""
        SELECT id_producto, nombre, precio
        FROM productos
        WHERE id_categoria = %s
    """, (id_categoria,))
    productos = cur.fetchall()
    return jsonify(productos)

@app.route("/test_db")
def test_db():
    try:
        cur = mysql.connection.cursor()
        cur.execute("SHOW TABLES;")
        tablas = cur.fetchall()
        return f"✅ Conectado correctamente. Tablas: {tablas}"
    except Exception as e:
        return f"❌ Error de conexión: {e}"

# -------------------- FIN --------------------
if __name__ == '__main__':
    app.run(debug=True, host='0.0.0.0', port=5000, threaded=True)
