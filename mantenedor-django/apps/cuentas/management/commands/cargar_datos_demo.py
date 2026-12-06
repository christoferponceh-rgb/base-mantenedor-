"""
Carga datos de demostración (ficticios) para probar el sistema:

    python manage.py cargar_datos_demo

Crea la Bolsa, dos corredoras, cuatro usuarios (uno por rol), mercados,
instrumentos y algunas calificaciones. Todas las calificaciones se guardan con
los mismos servicios que usa la API, así que también generan eventos de
auditoría. Se puede ejecutar más de una vez: lo que ya existe no se duplica.
"""
from datetime import date

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.auditoria.contexto import contexto_bd
from apps.calificaciones.models import Calificacion
from apps.calificaciones.servicios import DatosCalificacion, guardar_calificacion
from apps.catalogo.models import Instrumento, Mercado
from apps.cuentas.models import Institucion, Usuario

CLAVE_DEMO = "Demo2026!"


class Command(BaseCommand):
    help = "Carga datos ficticios de demostración."

    @transaction.atomic
    def handle(self, *args, **opciones):
        bolsa, _ = Institucion.objects.get_or_create(
            id_institucion="BOLSA", defaults={"tipo_institucion": Institucion.BOLSA, "nombre": "Bolsa (nuam)"})
        cor_a, _ = Institucion.objects.get_or_create(
            id_institucion="COR_001", defaults={"tipo_institucion": Institucion.CORREDORA,
                                                "nombre": "Corredora Andes (ficticia)"})
        cor_b, _ = Institucion.objects.get_or_create(
            id_institucion="COR_002", defaults={"tipo_institucion": Institucion.CORREDORA,
                                                "nombre": "Corredora Pacífico (ficticia)"})

        usuarios = {}
        for username, rol, inst, nombre, staff in [
            ("admin_nuam", Usuario.ADMIN_NUAM, bolsa, "Administrador NUAM", True),
            ("corredor_a", Usuario.CORREDOR, cor_a, "Operador Andes", False),
            ("corredor_b", Usuario.CORREDOR, cor_b, "Operador Pacífico", False),
            ("auditor", Usuario.AUDITOR, bolsa, "Auditor", False),
        ]:
            u, creado = Usuario.objects.get_or_create(
                username=username,
                defaults={"rol": rol, "institucion": inst, "first_name": nombre,
                          "is_staff": staff, "is_superuser": staff})
            if creado:
                u.set_password(CLAVE_DEMO)
                u.save()
            usuarios[username] = u

        for codigo, nombre in [("ACN", "Acciones"), ("CFI", "Cuotas de fondos de inversión"),
                               ("CFM", "Cuotas de fondos mutuos")]:
            Mercado.objects.get_or_create(codigo_mercado=codigo, defaults={"nombre": nombre})

        for mercado, codigo, desc in [
            ("ACN", "AGUASUR", "Aguas del Sur S.A. (ficticia)"),
            ("ACN", "MINERANDES", "Minera Andes S.A. (ficticia)"),
            ("ACN", "RETAILCL", "Retail Chile S.A. (ficticia)"),
            ("CFI", "FONDOCFI1", "Fondo de inversión 1 (ficticio)"),
            ("CFM", "FMUTUO1", "Fondo mutuo 1 (ficticio)"),
        ]:
            Instrumento.objects.get_or_create(
                mercado_id=mercado, codigo_instrumento=codigo, propietario=bolsa, defaults={"descripcion": desc})

        if Calificacion.objects.exists():
            self.stdout.write("Ya hay calificaciones: no se agregan más.")
        else:
            self._calificaciones(usuarios)

        self.stdout.write(self.style.SUCCESS(
            f"Datos de demostración listos. Usuarios: admin_nuam, corredor_a, corredor_b, auditor. "
            f"Contraseña de todos: {CLAVE_DEMO}"))

    def _calificaciones(self, u):
        def montos(**valores):
            return {f"monto_{int(k[1:]):02d}": str(v) for k, v in valores.items()}

        admin = u["admin_nuam"]
        with contexto_bd(admin, metodo="MANUAL"):
            for instr, sec, m in [
                ("AGUASUR", 1, montos(m8=100750000, m9=50250000, m11=41770580)),  # ejemplo CP-FUN-01
                ("MINERANDES", 1, montos(m8=80000000, m10=20000000)),
                ("RETAILCL", 2, montos(m8=1000000, m9=1000000, m12=2000000, m20=500000)),
            ]:
                guardar_calificacion(admin, DatosCalificacion(
                    ejercicio=2026, mercado="ACN", instrumento=instr, secuencia_evento=sec,
                    fecha_pago=date(2026, 5, 15), modo="MONTOS", montos=m, descripcion="Dividendo definitivo"),
                    "MANUAL")
            guardar_calificacion(admin, DatosCalificacion(
                ejercicio=2026, mercado="CFI", instrumento="FONDOCFI1", secuencia_evento=1,
                fecha_pago=date(2026, 4, 30), modo="FACTORES",
                factores={"factor_08": "0.60000000", "factor_09": "0.40000000"}), "MANUAL")

        a = u["corredor_a"]
        with contexto_bd(a, metodo="MANUAL"):
            # Ajuste local de un evento de la Bolsa: la corredora A verá esta versión.
            guardar_calificacion(a, DatosCalificacion(
                ejercicio=2026, mercado="ACN", instrumento="MINERANDES", secuencia_evento=1,
                fecha_pago=date(2026, 5, 15), modo="FACTORES", descripcion="Ajuste local",
                factores={"factor_08": "0.70000000", "factor_10": "0.30000000"}), "MANUAL")
            # Instrumento no inscrito (HU-02): secuencia > 10.000.
            guardar_calificacion(a, DatosCalificacion(
                ejercicio=2026, mercado="ACN", instrumento="PRIVADA1", secuencia_evento=10001,
                fecha_pago=date(2026, 6, 1), modo="MONTOS", instrumento_no_inscrito=True,
                descripcion_instrumento="Sociedad privada (ficticia)", montos=montos(m8=500000, m9=500000)),
                "MANUAL")

        b = u["corredor_b"]
        with contexto_bd(b, metodo="MANUAL"):
            guardar_calificacion(b, DatosCalificacion(
                ejercicio=2026, mercado="ACN", instrumento="PRIVADA9", secuencia_evento=10050,
                fecha_pago=date(2026, 6, 10), modo="FACTORES", instrumento_no_inscrito=True,
                factores={"factor_08": "1.00000000"}), "MANUAL")
