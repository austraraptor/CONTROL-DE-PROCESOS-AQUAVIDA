# -*- coding: utf-8 -*-
"""
Control estadístico de procesos – Embotelladora AquaVida S.A.C. (empresa simulada, Puno)
Línea de llenado de agua de mesa en botellas PET de 500 ml.

Este script:
  1) genera los datos simulados con el generador Mersenne Twister (MT19937, semilla 2026);
  2) construye los gráficos de control (X-barra y R, I-MR, p, c y EWMA);
  3) aplica las pruebas previas (normalidad, independencia, homogeneidad de varianzas);
  4) calcula los índices de capacidad (Cp, Cpk, Pp, Ppk) con intervalos bootstrap;
  5) guarda la base de datos (Excel y CSV), las figuras (PNG) y los resultados (JSON).

Requisitos: Python 3.10+, numpy, pandas, scipy, matplotlib, openpyxl.
Uso: python aquavida_cep.py   (guarda los datos en datos/ y las figuras en figuras/)
"""
import json
import textwrap
from datetime import datetime, timedelta

import numpy as np
import pandas as pd
from scipy import stats
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch

# ----------------------------------------------------------------------------
# 0. Parámetros generales
# ----------------------------------------------------------------------------
SEMILLA = 2026
rng = np.random.Generator(np.random.MT19937(SEMILLA))   # Mersenne Twister

DIAS = 5                      # lunes 23 a viernes 27 de noviembre de 2026
SUB_POR_DIA = 16              # 2 turnos de 8 h, un subgrupo por hora
N_SUB = DIAS * SUB_POR_DIA    # 80 subgrupos
FASE1 = 48                    # días 1-3 (Fase I); días 4-5 (Fase II)
n = 5                         # botellas por subgrupo (una por válvula)
LEI, LES, NOM = 495.0, 505.0, 500.0           # especificación del volumen (ml)
P_LEI, P_LES = 1.30, 1.70                     # presión del tanque (bar)
V_LEI, V_LES = 18.0, 22.0                     # velocidad de la línea (bot/min)
A2, D3, D4, d2 = 0.577, 0.0, 2.114, 2.326     # constantes para n = 5
E2, D4_MR, d2_MR = 2.660, 3.267, 1.128        # constantes para I-MR (n = 2)
FECHA0 = datetime(2026, 11, 23)
VALV = ["V1", "V2", "V3", "V4", "V5"]
OUT = "."
import os
DAT, FIG = "datos", "figuras"
os.makedirs(DAT, exist_ok=True); os.makedirs(FIG, exist_ok=True)

# ----------------------------------------------------------------------------
# 1. Generación de datos
# ----------------------------------------------------------------------------
def hora_subgrupo(s):
    """Fecha y hora del subgrupo s (1..80): cada hora a las hh:30 desde las 06:30."""
    d, k = divmod(s - 1, SUB_POR_DIA)
    return FECHA0 + timedelta(days=d, hours=6.5 + k)

def turno(dt):
    return "T1 (06:00-14:00)" if dt.hour < 14 else "T2 (14:00-22:00)"

# 1.1 Presión del tanque y velocidad de la línea: una lectura cada 30 minutos
N_LECT = DIAS * 32
lect_t, pres, vel = [], [], []
for r in range(1, N_LECT + 1):
    d, j = divmod(r - 1, 32)
    t = FECHA0 + timedelta(days=d, hours=6.5 + 0.5 * j)
    fase2 = d >= 3
    pres.append(rng.normal(1.50, 0.035 if fase2 else 0.045))
    vel.append(rng.normal(20.0, 0.45 if fase2 else 0.60))
    lect_t.append(t)
pres, vel = np.array(pres), np.array(vel)
# Causas especiales (Fase I)
pres[26], pres[27] = 1.10, 1.18            # lecturas 27 y 28: falla de la bomba de alimentación
vel[72:76] = [24.6, 25.1, 24.8, 24.3]      # lecturas 73 a 76: velocidad subida por pedido urgente
pres = np.round(pres, 2)
vel = np.round(vel, 1)

# 1.2 Volumen de llenado: 80 subgrupos de 5 botellas (una por válvula)
BETA, GAMMA = 10.0, -0.7     # ml por bar de presión; ml por botella/min de velocidad
ef_v_f1 = np.array([0.0, -0.6, 2.2, 0.4, -0.7])   # efecto de cada válvula antes del ajuste
ef_v_f2 = np.array([0.0, -0.4, 0.3, 0.2, -0.3])   # después de recalibrar la válvula 3
filas = []
for s in range(1, N_SUB + 1):
    f1 = s <= FASE1
    r = 2 * s - 1                              # lectura de presión/velocidad a la hora del subgrupo
    P, V = pres[r - 1], vel[r - 1]
    mu, ef, sw = (500.6, ef_v_f1, 1.85) if f1 else (500.2, ef_v_f2, 1.25)
    dt = hora_subgrupo(s)
    for j in range(n):
        x = (mu + ef[j] + BETA * (P - 1.5) + GAMMA * (V - 20.0)
             + rng.normal(0, sw) + rng.normal(0, 0.15))      # proceso + error de medición
        if s == 29 and j == 2:
            x -= 14.0                          # válvula 3 parcialmente obstruida
        filas.append(dict(subgrupo=s, fecha=dt.strftime("%d/%m/%Y"), hora=dt.strftime("%H:%M"),
                          turno=turno(dt), valvula=VALV[j], volumen_ml=round(x, 1),
                          presion_bar=P, velocidad_bpm=V, fase="I" if f1 else "II"))
vol = pd.DataFrame(filas)

# 1.3 Atributos (inspección visual por hora)
TIPOS_MAY = ["Nivel bajo visible", "Tapa floja o mal enroscada", "Envase deformado",
             "Etiqueta ausente o muy torcida", "Partícula o turbidez visible"]
P_MAY = [0.34, 0.28, 0.16, 0.12, 0.10]
TIPOS_MEN = ["Etiqueta desalineada leve", "Rayón en el envase", "Código de lote borroso",
             "Rebaba en la tapa", "Burbuja en la etiqueta"]
P_MEN = [0.32, 0.24, 0.18, 0.14, 0.12]
att = []
for s in range(1, N_SUB + 1):
    f1 = s <= FASE1
    dt = hora_subgrupo(s)
    ni = int(rng.integers(40, 61))                      # botellas inspeccionadas (40 a 60)
    di = int(rng.binomial(ni, 0.032 if f1 else 0.020))  # botellas no conformes (defecto mayor)
    tipos_may = rng.multinomial(di, P_MAY)
    if s in (14, 29):                                   # causas especiales: nivel bajo
        extra = 6 if s == 14 else 7
        di += extra
        tipos_may[0] += extra
    if s == 35:                                         # lote de tapas con rosca defectuosa
        di += 4
        tipos_may[1] += 4
    ci = int(rng.poisson(3.1 if f1 else 2.9))           # defectos menores en 25 botellas
    tipos_men = rng.multinomial(ci, P_MEN)
    if s == 22:                                         # rollo de etiquetas defectuoso
        ci += 7
        tipos_men[0] += 5
        tipos_men[4] += 2
    row = dict(subgrupo=s, fecha=dt.strftime("%d/%m/%Y"), hora=dt.strftime("%H:%M"), turno=turno(dt),
               inspeccionadas=ni, no_conformes=di, proporcion=round(di / ni, 4), defectos_menores=ci,
               fase="I" if f1 else "II")
    row.update({f"may_{k}": int(v) for k, v in zip(TIPOS_MAY, tipos_may)})
    row.update({f"men_{k}": int(v) for k, v in zip(TIPOS_MEN, tipos_men)})
    att.append(row)
att = pd.DataFrame(att)

lect = pd.DataFrame(dict(lectura=range(1, N_LECT + 1),
                         fecha=[t.strftime("%d/%m/%Y") for t in lect_t],
                         hora=[t.strftime("%H:%M") for t in lect_t],
                         turno=[turno(t) for t in lect_t],
                         presion_bar=pres, velocidad_bpm=vel,
                         fase=["I" if i < 96 else "II" for i in range(N_LECT)]))

# Formato ancho del volumen (una fila por subgrupo)
ancho = vol.pivot(index="subgrupo", columns="valvula", values="volumen_ml").reset_index()
ancho = ancho.merge(vol.groupby("subgrupo")[["fecha", "hora", "turno", "presion_bar", "velocidad_bpm", "fase"]].first().reset_index())
ancho["media"] = ancho[VALV].mean(axis=1).round(2)
ancho["rango"] = (ancho[VALV].max(axis=1) - ancho[VALV].min(axis=1)).round(1)

R = {"conteos": dict(volumen=len(vol), lecturas=len(lect), inspecciones=len(att),
                     total=len(vol) + len(lect) + len(att),
                     botellas_inspeccionadas=int(att.inspeccionadas.sum()),
                     botellas_c=int(25 * len(att)))}

# ----------------------------------------------------------------------------
# 2. Funciones de apoyo
# ----------------------------------------------------------------------------
def reglas(x, lc, lsc, lic, ini=0):
    """Puntos fuera de límites, rachas de 8 de un lado y tendencias de 6 (índices base 1)."""
    x = np.asarray(x)
    fuera = [int(i + 1 + ini) for i in np.where((x > lsc) | (x < lic))[0]]
    racha, lado, cnt = set(), 0, 0
    for i, v in enumerate(x):
        s = 1 if v > lc else (-1 if v < lc else 0)
        cnt = cnt + 1 if (s == lado and s != 0) else 1
        lado = s
        if cnt >= 8:
            racha.update(range(i - cnt + 2 + ini, i + 2 + ini))
    tend, up, dn = set(), 1, 1
    for i in range(1, len(x)):
        up = up + 1 if x[i] > x[i - 1] else 1
        dn = dn + 1 if x[i] < x[i - 1] else 1
        if up >= 6:
            tend.update(range(i - up + 2 + ini, i + 2 + ini))
        if dn >= 6:
            tend.update(range(i - dn + 2 + ini, i + 2 + ini))
    return fuera, sorted(racha), sorted(tend)

def lim_xr(df):
    xbb, rb = df.media.mean(), df.rango.mean()
    return dict(xbb=xbb, rb=rb, lsc_x=xbb + A2 * rb, lic_x=xbb - A2 * rb,
                lsc_r=D4 * rb, lic_r=D3 * rb, sigma=rb / d2)

def lim_imr(x):
    x = np.asarray(x, float)
    mr = np.abs(np.diff(x))
    xb, mrb = x.mean(), mr.mean()
    return dict(xb=xb, mrb=mrb, lsc=xb + E2 * mrb, lic=xb - E2 * mrb, lsc_mr=D4_MR * mrb, sigma=mrb / d2_MR)

def fmt(v, k=2):
    return float(round(v, k))

# ----------------------------------------------------------------------------
# 3. Volumen: X-barra y R (Fase I con depuración)
# ----------------------------------------------------------------------------
f1 = ancho[ancho.fase == "I"].copy()
f2 = ancho[ancho.fase == "II"].copy()
L0 = lim_xr(f1)
excl, it, Lk = [], f1.copy(), L0
while True:
    malos = it[(it.media > Lk["lsc_x"]) | (it.media < Lk["lic_x"]) | (it.rango > Lk["lsc_r"])].subgrupo.tolist()
    if not malos:
        break
    excl += malos
    it = it[~it.subgrupo.isin(malos)]
    Lk = lim_xr(it)
L1 = Lk
f1_dep = it
fx2, rx2, tx2 = reglas(f2.media.values, L1["xbb"], L1["lsc_x"], L1["lic_x"], ini=FASE1)
fr2, rr2, tr2 = reglas(f2.rango.values, L1["rb"], L1["lsc_r"], L1["lic_r"], ini=FASE1)
Lrev = lim_xr(f2)
R["xr"] = dict(ini={k: fmt(v, 3) for k, v in L0.items()}, dep={k: fmt(v, 3) for k, v in L1.items()},
               rev_f2={k: fmt(v, 3) for k, v in Lrev.items()},
               excluidos=[int(e) for e in excl], n_dep=int(len(f1_dep)),
               f2_fuera_x=fx2, f2_racha_x=rx2, f2_tend_x=tx2, f2_fuera_r=fr2, f2_racha_r=rr2, f2_tend_r=tr2,
               med_f2=fmt(f2.media.mean(), 2), rb_f2=fmt(f2.rango.mean(), 2),
               detalle_excl={int(s): dict(media=fmt(f1.set_index("subgrupo").loc[s, "media"]),
                                          rango=fmt(f1.set_index("subgrupo").loc[s, "rango"], 1),
                                          hora=f1.set_index("subgrupo").loc[s, "hora"],
                                          fecha=f1.set_index("subgrupo").loc[s, "fecha"]) for s in excl})

# ----------------------------------------------------------------------------
# 4. Presión y velocidad: I-MR (Fase I = lecturas 1-96)
# ----------------------------------------------------------------------------
def imr_fase(x, nombre):
    x1, x2 = x[:96], x[96:]
    L0 = lim_imr(x1)
    keep = np.ones(96, bool)
    Lk = L0
    while True:
        idx = np.where(keep & ((x1 > Lk["lsc"]) | (x1 < Lk["lic"])))[0]
        if len(idx) == 0:
            break
        keep[idx] = False
        xs = x1[keep]
        # rango móvil solo entre lecturas consecutivas conservadas
        mr = np.array([abs(x1[i] - x1[i - 1]) for i in range(1, 96) if keep[i] and keep[i - 1]])
        Lk = dict(xb=xs.mean(), mrb=mr.mean(), lsc=xs.mean() + E2 * mr.mean(),
                  lic=xs.mean() - E2 * mr.mean(), lsc_mr=D4_MR * mr.mean(), sigma=mr.mean() / d2_MR)
    fx, rx, tx = reglas(x2, Lk["xb"], Lk["lsc"], Lk["lic"], ini=96)
    mr2 = np.abs(np.diff(x2))
    fmr = [int(i + 98) for i in np.where(mr2 > Lk["lsc_mr"])[0]]
    return dict(ini={k: fmt(v, 4) for k, v in L0.items()}, dep={k: fmt(v, 4) for k, v in Lk.items()},
                excluidas=[int(i + 1) for i in np.where(~keep)[0]],
                f2_fuera=fx, f2_racha=rx, f2_tend=tx, f2_fuera_mr=fmr,
                med_f2=fmt(x2.mean(), 3), sd_f2=fmt(x2.std(ddof=1), 3), keep=keep)

R["pres"] = imr_fase(pres, "presión")
R["vel"] = imr_fase(vel, "velocidad")

# ----------------------------------------------------------------------------
# 5. Atributos: gráfico p (n variable) y gráfico c
# ----------------------------------------------------------------------------
a1, a2 = att[att.fase == "I"].copy(), att[att.fase == "II"].copy()
def p_lim(df):
    pb = df.no_conformes.sum() / df.inspeccionadas.sum()
    return pb
pb0 = p_lim(a1)
keep_p = a1.copy()
pbk, exc_p = pb0, []
while True:
    u = pbk + 3 * np.sqrt(pbk * (1 - pbk) / keep_p.inspeccionadas)
    l = np.clip(pbk - 3 * np.sqrt(pbk * (1 - pbk) / keep_p.inspeccionadas), 0, None)
    malos = keep_p[(keep_p.proporcion > u) | (keep_p.proporcion < l)].subgrupo.tolist()
    if not malos:
        break
    exc_p += malos
    keep_p = keep_p[~keep_p.subgrupo.isin(malos)]
    pbk = p_lim(keep_p)
u2 = pbk + 3 * np.sqrt(pbk * (1 - pbk) / a2.inspeccionadas.values)
l2 = np.clip(pbk - 3 * np.sqrt(pbk * (1 - pbk) / a2.inspeccionadas.values), 0, None)
fp2 = [int(s) for s, pv, uu, ll in zip(a2.subgrupo, a2.proporcion, u2, l2) if pv > uu or pv < ll]
_, rp2, _ = reglas(a2.proporcion.values, pbk, 9, -9, ini=FASE1)
pb2 = a2.no_conformes.sum() / a2.inspeccionadas.sum()
R["p"] = dict(pb0=fmt(pb0, 4), pbk=fmt(pbk, 4), excluidos=[int(e) for e in exc_p],
              f2_fuera=fp2, f2_racha=rp2, pb_f2=fmt(pb2, 4),
              lsc_med=fmt(float(np.mean(pbk + 3 * np.sqrt(pbk * (1 - pbk) / att.inspeccionadas))), 4),
              n_min=int(att.inspeccionadas.min()), n_max=int(att.inspeccionadas.max()),
              n_med=fmt(att.inspeccionadas.mean(), 1),
              det={int(s): dict(d=int(a1.set_index("subgrupo").loc[s, "no_conformes"]),
                                n=int(a1.set_index("subgrupo").loc[s, "inspeccionadas"])) for s in exc_p})

cb0 = a1.defectos_menores.mean()
keep_c, cbk, exc_c = a1.copy(), cb0, []
while True:
    u, l = cbk + 3 * np.sqrt(cbk), max(cbk - 3 * np.sqrt(cbk), 0)
    malos = keep_c[(keep_c.defectos_menores > u) | (keep_c.defectos_menores < l)].subgrupo.tolist()
    if not malos:
        break
    exc_c += malos
    keep_c = keep_c[~keep_c.subgrupo.isin(malos)]
    cbk = keep_c.defectos_menores.mean()
uc, lc_ = cbk + 3 * np.sqrt(cbk), max(cbk - 3 * np.sqrt(cbk), 0)
fc2, rc2, tc2 = reglas(a2.defectos_menores.values, cbk, uc, lc_, ini=FASE1)
R["c"] = dict(cb0=fmt(cb0, 3), cbk=fmt(cbk, 3), lsc=fmt(uc, 3), lic=fmt(lc_, 3),
              lsc0=fmt(cb0 + 3 * np.sqrt(cb0), 3), excluidos=[int(e) for e in exc_c],
              f2_fuera=fc2, f2_racha=rc2, cb_f2=fmt(a2.defectos_menores.mean(), 3),
              det={int(s): int(a1.set_index("subgrupo").loc[s, "defectos_menores"]) for s in exc_c})

# ----------------------------------------------------------------------------
# 6. EWMA de las medias del volumen (Fase II, parámetros de la Fase I depurada)
# ----------------------------------------------------------------------------
LAM, LL = 0.2, 3.0
mu0, sx = L1["xbb"], L1["sigma"] / np.sqrt(n)
z, zs = mu0, []
for v in f2.media.values:
    z = LAM * v + (1 - LAM) * z
    zs.append(z)
zs = np.array(zs)
i_ = np.arange(1, len(zs) + 1)
fac = LL * sx * np.sqrt(LAM / (2 - LAM) * (1 - (1 - LAM) ** (2 * i_)))
ew_sig = [int(FASE1 + k) for k in np.where((zs > mu0 + fac) | (zs < mu0 - fac))[0] + 1]
R["ewma"] = dict(lam=LAM, L=LL, mu0=fmt(mu0, 3), sx=fmt(sx, 4), primera=ew_sig[0] if ew_sig else None,
                 senales=ew_sig, lsc_asint=fmt(mu0 + LL * sx * np.sqrt(LAM / (2 - LAM)), 3),
                 lic_asint=fmt(mu0 - LL * sx * np.sqrt(LAM / (2 - LAM)), 3))

# ----------------------------------------------------------------------------
# 7. Pruebas previas
# ----------------------------------------------------------------------------
v1d = vol[vol.subgrupo.isin(f1_dep.subgrupo)]
v2 = vol[vol.fase == "II"]
def runs_test(x):
    med = np.median(x)
    s = np.array([1 if v > med else 0 for v in x if v != med])
    n1, n2 = s.sum(), len(s) - s.sum()
    r = 1 + np.sum(s[1:] != s[:-1])
    mu = 2 * n1 * n2 / (n1 + n2) + 1
    var = 2 * n1 * n2 * (2 * n1 * n2 - n1 - n2) / ((n1 + n2) ** 2 * (n1 + n2 - 1))
    zz = (r - mu) / np.sqrt(var)
    return int(r), float(2 * (1 - stats.norm.cdf(abs(zz))))
def ac1(x):
    x = np.asarray(x) - np.mean(x)
    return float(np.sum(x[1:] * x[:-1]) / np.sum(x * x))
pk = R["pres"]["keep"]; vk = R["vel"]["keep"]
pre = {}
for nombre, x1, x2 in [("volumen", v1d.volumen_ml.values, v2.volumen_ml.values),
                       ("presion", pres[:96][pk], pres[96:]),
                       ("velocidad", vel[:96][vk], vel[96:])]:
    pre[nombre] = dict(sw_f1=fmt(stats.shapiro(x1).pvalue, 3), sw_f2=fmt(stats.shapiro(x2).pvalue, 3),
                       n_f1=int(len(x1)), n_f2=int(len(x2)))
med1, med2 = f1_dep.media.values, f2.media.values
pre["independencia"] = dict(ac1_f1=fmt(ac1(med1), 3), ac1_f2=fmt(ac1(med2), 3),
                            lim_f1=fmt(2 / np.sqrt(len(med1)), 3), lim_f2=fmt(2 / np.sqrt(len(med2)), 3),
                            runs_p_f1=fmt(runs_test(med1)[1], 3), runs_p_f2=fmt(runs_test(med2)[1], 3))
g1 = [v1d[v1d.valvula == v].volumen_ml.values for v in VALV]
g2 = [v2[v2.valvula == v].volumen_ml.values for v in VALV]
pre["homogeneidad"] = dict(lev_f1=fmt(stats.levene(*g1).pvalue, 3), lev_f2=fmt(stats.levene(*g2).pvalue, 3),
                           bart_f1=fmt(stats.bartlett(*g1).pvalue, 3), bart_f2=fmt(stats.bartlett(*g2).pvalue, 3),
                           anova_f1=float(stats.f_oneway(*g1).pvalue), anova_f2=fmt(stats.f_oneway(*g2).pvalue, 3),
                           medias_f1={v: fmt(g.mean()) for v, g in zip(VALV, g1)},
                           medias_f2={v: fmt(g.mean()) for v, g in zip(VALV, g2)},
                           sd_f1={v: fmt(g.std(ddof=1)) for v, g in zip(VALV, g1)},
                           sd_f2={v: fmt(g.std(ddof=1)) for v, g in zip(VALV, g2)})
R["pruebas"] = pre

# Correlación con las variables de apoyo (medias de subgrupo, Fase I completa)
R["corr"] = dict(r_pres=fmt(stats.pearsonr(f1.presion_bar, f1.media)[0], 3),
                 p_pres=float(stats.pearsonr(f1.presion_bar, f1.media)[1]),
                 r_vel=fmt(stats.pearsonr(f1.velocidad_bpm, f1.media)[0], 3),
                 p_vel=float(stats.pearsonr(f1.velocidad_bpm, f1.media)[1]),
                 pend_pres=fmt(np.polyfit(f1.presion_bar, f1.media, 1)[0], 2),
                 pend_vel=fmt(np.polyfit(f1.velocidad_bpm, f1.media, 1)[0], 2))

# ----------------------------------------------------------------------------
# 8. Capacidad (con intervalos bootstrap por subgrupos)
# ----------------------------------------------------------------------------
def cap(mu, s_cp, s_pp, lei, les):
    return dict(media=mu, s_cp=s_cp, s_pp=s_pp, cp=(les - lei) / (6 * s_cp),
                cpk=min(les - mu, mu - lei) / (3 * s_cp), pp=(les - lei) / (6 * s_pp),
                ppk=min(les - mu, mu - lei) / (3 * s_pp),
                ppm=1e6 * (stats.norm.cdf((lei - mu) / s_cp) + stats.norm.sf((les - mu) / s_cp)))

def cap_vol(dfw, dfl, B=2000):
    base = cap(dfw.media.mean(), dfw.rango.mean() / d2, dfl.volumen_ml.std(ddof=1), LEI, LES)
    M = dfw[VALV].values
    bc, bp = [], []
    for _ in range(B):
        mm = M[rng.integers(0, len(M), len(M))]
        mu = mm.mean()
        s1 = (mm.max(1) - mm.min(1)).mean() / d2
        s2 = mm.std(ddof=1)
        bc.append(min(LES - mu, mu - LEI) / (3 * s1))
        bp.append(min(LES - mu, mu - LEI) / (3 * s2))
    base.update(cpk_ic=[float(np.percentile(bc, 2.5)), float(np.percentile(bc, 97.5))],
                ppk_ic=[float(np.percentile(bp, 2.5)), float(np.percentile(bp, 97.5))])
    obs = dfl.volumen_ml
    base.update(fuera_obs=float(((obs < LEI) | (obs > LES)).mean() * 100),
                bajo_obs=float((obs < LEI).mean() * 100), alto_obs=float((obs > LES).mean() * 100),
                n=int(len(obs)))
    return base, np.array(bc)

c1, boot1 = cap_vol(f1_dep, v1d)
c2, boot2 = cap_vol(f2, v2)
v1_all = vol[vol.fase == "I"].volumen_ml
R["cap_vol"] = dict(f1={k: (fmt(v, 4) if not isinstance(v, list) else [fmt(x, 3) for x in v]) for k, v in c1.items()},
                    f2={k: (fmt(v, 4) if not isinstance(v, list) else [fmt(x, 3) for x in v]) for k, v in c2.items()},
                    fuera_f1_total=fmt(((v1_all < LEI) | (v1_all > LES)).mean() * 100, 2),
                    n_f1_total=int(len(v1_all)),
                    bajo_f1_total=int((v1_all < LEI).sum()), alto_f1_total=int((v1_all > LES).sum()),
                    fuera_f2_n=int(((v2.volumen_ml < LEI) | (v2.volumen_ml > LES)).sum()))
for nombre, x, k_, lei, les in [("pres", pres, R["pres"], P_LEI, P_LES), ("vel", vel, R["vel"], V_LEI, V_LES)]:
    x1, x2 = x[:96][k_["keep"]], x[96:]
    c = cap(x1.mean(), k_["dep"]["sigma"], x1.std(ddof=1), lei, les)
    c2_ = cap(x2.mean(), np.abs(np.diff(x2)).mean() / d2_MR, x2.std(ddof=1), lei, les)
    R[f"cap_{nombre}"] = {kk: fmt(vv, 4) for kk, vv in c.items()}
    R[f"cap_{nombre}_f2"] = {kk: fmt(vv, 4) for kk, vv in c2_.items()}
for k_ in ("pres", "vel"):
    R[k_].pop("keep")

# Nivel sigma de corto plazo (Z = 3·Cpk)
for f in ("f1", "f2"):
    R["cap_vol"][f]["z"] = fmt(3 * R["cap_vol"][f]["cpk"], 2)

# Pareto
may = att[[f"may_{t}" for t in TIPOS_MAY]].sum().rename(lambda s: s[4:]).sort_values(ascending=False)
men = att[[f"men_{t}" for t in TIPOS_MEN]].sum().rename(lambda s: s[4:]).sort_values(ascending=False)
R["pareto"] = dict(may={k: int(v) for k, v in may.items()}, men={k: int(v) for k, v in men.items()},
                   may_cum={k: fmt(v, 1) for k, v in (may.cumsum() / may.sum() * 100).items()},
                   men_cum={k: fmt(v, 1) for k, v in (men.cumsum() / men.sum() * 100).items()})

# Descriptivos
def desc(x):
    x = np.asarray(x, float)
    return dict(n=int(len(x)), media=fmt(x.mean(), 3), sd=fmt(x.std(ddof=1), 3),
                min=fmt(x.min(), 2), max=fmt(x.max(), 2), cv=fmt(x.std(ddof=1) / x.mean() * 100, 2))
R["desc"] = {"volumen": desc(vol.volumen_ml), "presion": desc(pres), "velocidad": desc(vel),
             "volumen_f1": desc(v1_all), "volumen_f2": desc(v2.volumen_ml),
             "p": dict(insp=int(att.inspeccionadas.sum()), nc=int(att.no_conformes.sum()),
                       pct=fmt(att.no_conformes.sum() / att.inspeccionadas.sum() * 100, 2)),
             "c": dict(muestras=len(att), defectos=int(att.defectos_menores.sum()),
                       media=fmt(att.defectos_menores.mean(), 2))}

# ----------------------------------------------------------------------------
# 9. Figuras
# ----------------------------------------------------------------------------
AZ, RO, VE, GR = "#1f4e79", "#c0392b", "#2e7d32", "#7f7f7f"
plt.rcParams.update({"font.size": 9, "axes.titlesize": 10, "font.family": "DejaVu Sans"})

def marca(ax, xs, ys):
    ax.plot(xs, ys, "o", ms=9, mfc="none", mec=RO, mew=1.8, zorder=5)

def lineas(ax, lc, lsc, lic, xr, etq=True):
    for y, c, ls, t in [(lc, VE, "-", "LC"), (lsc, RO, "--", "LSC"), (lic, RO, "--", "LIC")]:
        ax.plot(xr, [y, y], color=c, ls=ls, lw=1.1)
        if etq:
            ax.text(xr[1] + 0.5, y, f"{t}={y:.2f}", va="center", fontsize=7, color=c)

# 9.1 Diagrama de flujo del proceso
fig, ax = plt.subplots(figsize=(9.5, 2.6)); ax.axis("off")
pasos = ["Captación y\ntratamiento\n(filtrado, UV)", "Lavado y\nenjuague de\nbotellas PET", "LLENADO\n(llenadora de\n5 válvulas)",
         "Tapado\n(roscado)", "Inspección\nvisual", "Etiquetado\ny codificado", "Empaque\n(paquetes\nde 15)"]
for i, ptxt in enumerate(pasos):
    x0 = i * 1.38
    col = "#f4b183" if "LLENADO" in ptxt else ("#c9daf8" if "Inspección" in ptxt else "#e7eef7")
    ax.add_patch(FancyBboxPatch((x0, 0.25), 1.12, 0.9, boxstyle="round,pad=0.03", fc=col, ec=AZ, lw=1.2))
    ax.text(x0 + 0.56, 0.7, ptxt, ha="center", va="center", fontsize=7.6)
    if i < len(pasos) - 1:
        ax.annotate("", xy=(x0 + 1.36, 0.7), xytext=(x0 + 1.14, 0.7), arrowprops=dict(arrowstyle="->", color=AZ, lw=1.4))
ax.text(2 * 1.38 + 0.56, 0.05, "V1: volumen · V2: presión · V3: velocidad", ha="center", fontsize=7, color=RO)
ax.text(4 * 1.38 + 0.56, 0.05, "V4: no conformes · V5: defectos", ha="center", fontsize=7, color=AZ)
ax.set_xlim(-0.1, 9.7); ax.set_ylim(-0.05, 1.25)
ax.set_title("Diagrama de flujo del proceso de embotellado de agua de mesa de 500 ml", fontsize=10)
plt.tight_layout(); plt.savefig(f"{FIG}/fig01_flujo.png", dpi=200); plt.close()

# 9.2 Pareto (defectos mayores y menores)
fig, axs = plt.subplots(1, 2, figsize=(10, 3.8))
for ax, ser, tit in [(axs[0], may, "a) Defectos mayores (botellas no conformes)"),
                     (axs[1], men, "b) Defectos menores de presentación")]:
    cum = ser.cumsum() / ser.sum() * 100
    lab = [textwrap.fill(t, 13) for t in ser.index]
    ax.bar(range(len(ser)), ser.values, color="#7fa7d1", edgecolor="k")
    for i, v in enumerate(ser.values):
        ax.text(i, v + 0.5, str(v), ha="center", fontsize=7)
    ax2 = ax.twinx(); ax2.plot(range(len(ser)), cum.values, "o-", color=RO); ax2.set_ylim(0, 105)
    ax2.axhline(80, color=GR, ls=":", lw=1); ax2.set_ylabel("% acumulado")
    ax.set_xticks(range(len(ser))); ax.set_xticklabels(lab, fontsize=6.8)
    ax.set_ylabel("Frecuencia"); ax.set_title(tit, fontsize=9)
plt.tight_layout(); plt.savefig(f"{FIG}/fig02_pareto.png", dpi=200); plt.close()

# 9.3 Estratificación por válvula
fig, axs = plt.subplots(1, 2, figsize=(9.5, 3.4), sharey=True)
for ax, gg, tit in [(axs[0], g1, "Fase I depurada (antes del ajuste)"), (axs[1], g2, "Fase II (después del ajuste)")]:
    ax.boxplot(gg, tick_labels=VALV, patch_artist=True, boxprops=dict(facecolor="#c9daf8"), medianprops=dict(color=RO))
    ax.axhline(LEI, color=RO, ls="--", lw=1); ax.axhline(LES, color=RO, ls="--", lw=1); ax.axhline(NOM, color=VE, lw=1)
    ax.set_title(tit); ax.set_xlabel("Válvula de la llenadora"); ax.grid(alpha=.3)
axs[0].set_ylabel("Volumen (ml)")
plt.tight_layout(); plt.savefig(f"{FIG}/fig03_valvulas.png", dpi=200); plt.close()

# 9.4 Dispersión
fig, axs = plt.subplots(1, 2, figsize=(9.5, 3.4))
for ax, xc, lab, rr in [(axs[0], "presion_bar", "Presión del tanque (bar)", R["corr"]["r_pres"]),
                        (axs[1], "velocidad_bpm", "Velocidad de la línea (botellas/min)", R["corr"]["r_vel"])]:
    ax.scatter(f1[xc], f1.media, s=18, color=AZ, alpha=.8)
    b = np.polyfit(f1[xc], f1.media, 1); xx = np.linspace(f1[xc].min(), f1[xc].max(), 10)
    ax.plot(xx, np.polyval(b, xx), color=RO); ax.set_xlabel(lab); ax.set_ylabel("Media del subgrupo (ml)")
    ax.set_title(f"r de Pearson = {rr:.2f}"); ax.grid(alpha=.3)
plt.tight_layout(); plt.savefig(f"{FIG}/fig04_dispersion.png", dpi=200); plt.close()

# 9.5 X-barra y R
x = ancho.subgrupo.values
fig, axs = plt.subplots(2, 1, figsize=(9.5, 6))
ax = axs[0]; ax.plot(x, ancho.media, "o-", color=AZ, ms=3.5, lw=1)
lineas(ax, L1["xbb"], L1["lsc_x"], L1["lic_x"], [0.5, 80.5])
ax.axvline(FASE1 + 0.5, color=GR, ls=":"); marca(ax, excl, ancho.set_index("subgrupo").loc[excl, "media"])
if rx2: marca(ax, rx2, ancho.set_index("subgrupo").loc[rx2, "media"])
ax.set_ylabel("Media (ml)"); ax.set_title("Gráfico X-barra del volumen de llenado (límites de la Fase I depurada)"); ax.grid(alpha=.3)
ax.text(24.5, 0.04, "Fase I (establecimiento de límites)", ha="center", va="bottom", color=GR, transform=ax.get_xaxis_transform(), fontsize=8)
ax.text(64.5, 0.04, "Fase II (monitoreo)", ha="center", va="bottom", color=GR, transform=ax.get_xaxis_transform(), fontsize=8)
ax = axs[1]; ax.plot(x, ancho.rango, "o-", color=AZ, ms=3.5, lw=1)
lineas(ax, L1["rb"], L1["lsc_r"], L1["lic_r"], [0.5, 80.5]); ax.axvline(FASE1 + 0.5, color=GR, ls=":")
marca(ax, excl, ancho.set_index("subgrupo").loc[excl, "rango"])
ax.set_ylabel("Rango (ml)"); ax.set_xlabel("Subgrupo (cada hora)"); ax.set_title("Gráfico R del volumen de llenado"); ax.grid(alpha=.3)
plt.tight_layout(); plt.savefig(f"{FIG}/fig05_xbarra_r.png", dpi=200); plt.close()

# 9.6 y 9.7 I-MR
def fig_imr(xv, Rk, nom, uni, fname, tit):
    xi = np.arange(1, len(xv) + 1); mr = np.r_[np.nan, np.abs(np.diff(xv))]
    L = Rk["dep"]
    fig, axs = plt.subplots(2, 1, figsize=(9.5, 5.6))
    ax = axs[0]; ax.plot(xi, xv, "o-", color=AZ, ms=3, lw=.9)
    lineas(ax, L["xb"], L["lsc"], L["lic"], [0.5, len(xv) + 0.5]); ax.axvline(96.5, color=GR, ls=":")
    ex = Rk["excluidas"]
    if ex: marca(ax, ex, xv[np.array(ex) - 1])
    ax.set_ylabel(f"{nom} ({uni})"); ax.set_title(f"Gráfico de valores individuales (I): {tit}"); ax.grid(alpha=.3)
    ax = axs[1]; ax.plot(xi, mr, "o-", color=AZ, ms=3, lw=.9)
    lineas(ax, L["mrb"], L["lsc_mr"], 0, [0.5, len(xv) + 0.5]); ax.axvline(96.5, color=GR, ls=":")
    big = [i + 1 for i in range(1, len(xv)) if mr[i] > L["lsc_mr"]]
    if big: marca(ax, big, mr[np.array(big) - 1])
    ax.set_ylabel(f"Rango móvil ({uni})"); ax.set_xlabel("Lectura (cada 30 minutos)"); ax.set_title("Gráfico de rango móvil (MR)"); ax.grid(alpha=.3)
    plt.tight_layout(); plt.savefig(f"{FIG}/{fname}", dpi=200); plt.close()
    return big
R["pres"]["mr_altos"] = fig_imr(pres, R["pres"], "Presión", "bar", "fig06_imr_presion.png", "presión del tanque")
R["vel"]["mr_altos"] = fig_imr(vel, R["vel"], "Velocidad", "bot/min", "fig07_imr_velocidad.png", "velocidad de la línea")

# 9.8 Gráfico p
uu = pbk + 3 * np.sqrt(pbk * (1 - pbk) / att.inspeccionadas.values)
ll = np.clip(pbk - 3 * np.sqrt(pbk * (1 - pbk) / att.inspeccionadas.values), 0, None)
fig, ax = plt.subplots(figsize=(9.5, 3.5))
ax.plot(x, att.proporcion, "o-", color=AZ, ms=3.5, lw=1)
ax.step(x, uu, where="mid", color=RO, ls="--", lw=1); ax.step(x, ll, where="mid", color=RO, ls="--", lw=1)
ax.axhline(pbk, color=VE); ax.axvline(FASE1 + 0.5, color=GR, ls=":")
marca(ax, exc_p, att.set_index("subgrupo").loc[exc_p, "proporcion"])
ax.set_title("Gráfico p: proporción de botellas no conformes por hora (n entre 40 y 60)")
ax.set_xlabel("Inspección (cada hora)"); ax.set_ylabel("Proporción no conforme"); ax.grid(alpha=.3)
plt.tight_layout(); plt.savefig(f"{FIG}/fig08_p.png", dpi=200); plt.close()

# 9.9 Gráfico c
fig, ax = plt.subplots(figsize=(9.5, 3.5))
ax.plot(x, att.defectos_menores, "o-", color=AZ, ms=3.5, lw=1)
lineas(ax, cbk, uc, lc_, [0.5, 80.5]); ax.axvline(FASE1 + 0.5, color=GR, ls=":")
marca(ax, exc_c, att.set_index("subgrupo").loc[exc_c, "defectos_menores"])
ax.set_title("Gráfico c: defectos menores de presentación por muestra de 25 botellas")
ax.set_xlabel("Muestra (cada hora)"); ax.set_ylabel("N.º de defectos"); ax.grid(alpha=.3)
plt.tight_layout(); plt.savefig(f"{FIG}/fig09_c.png", dpi=200); plt.close()

# 9.10 EWMA
fig, ax = plt.subplots(figsize=(9.5, 3.5))
xs2 = f2.subgrupo.values
ax.plot(xs2, f2.media, "s", color=GR, ms=3, label="Media del subgrupo")
ax.plot(xs2, zs, "o-", color=AZ, ms=3.5, lw=1, label="Estadístico EWMA")
ax.plot(xs2, mu0 + fac, color=RO, ls="--", lw=1, label="Límites EWMA"); ax.plot(xs2, mu0 - fac, color=RO, ls="--", lw=1)
ax.axhline(mu0, color=VE, lw=1, label="LC (Fase I)")
if ew_sig: marca(ax, ew_sig, zs[np.array(ew_sig) - FASE1 - 1])
ax.set_title(f"Gráfico EWMA de las medias del volumen en la Fase II (λ = {LAM}, L = {LL:.0f})")
ax.set_xlabel("Subgrupo"); ax.set_ylabel("Volumen (ml)"); ax.legend(fontsize=7, ncol=4, loc="upper right"); ax.grid(alpha=.3)
plt.tight_layout(); plt.savefig(f"{FIG}/fig10_ewma.png", dpi=200); plt.close()

# 9.11 Histogramas de capacidad
fig, axs = plt.subplots(1, 2, figsize=(9.5, 3.6), sharey=True)
for ax, dd, cc, tit in [(axs[0], v1d.volumen_ml, c1, "Fase I depurada"), (axs[1], v2.volumen_ml, c2, "Fase II")]:
    ax.hist(dd, bins=np.arange(490, 511, 1), density=True, color="#9dc3e6", edgecolor="k")
    xx = np.linspace(489, 511, 300); ax.plot(xx, stats.norm.pdf(xx, cc["media"], cc["s_pp"]), color=AZ)
    for y, t in [(LEI, "LEI"), (LES, "LES")]:
        ax.axvline(y, color=RO, ls="--"); ax.text(y, 0.97, t, color=RO, ha="center", va="top", fontsize=7, transform=ax.get_xaxis_transform(), bbox=dict(fc="white", ec="none", pad=0.5))
    ax.axvline(NOM, color=VE, lw=1)
    ax.set_title(f"{tit}: Cpk = {cc['cpk']:.2f}; Ppk = {cc['ppk']:.2f}"); ax.set_xlabel("Volumen (ml)"); ax.grid(alpha=.3)
axs[0].set_ylabel("Densidad")
plt.tight_layout(); plt.savefig(f"{FIG}/fig11_capacidad.png", dpi=200); plt.close()

# 9.12 Distribución bootstrap del Cpk
fig, ax = plt.subplots(figsize=(8, 3.1))
ax.hist(boot1, bins=40, alpha=.7, color="#f4b183", edgecolor="k", label="Fase I depurada")
ax.hist(boot2, bins=40, alpha=.7, color="#9dc3e6", edgecolor="k", label="Fase II")
ax.axvline(1.33, color=RO, ls="--"); ax.text(1.335, ax.get_ylim()[1] * 0.9, "Meta 1,33", color=RO, fontsize=7)
ax.axvline(1.0, color=GR, ls=":"); ax.set_xlabel("Cpk (2 000 remuestras bootstrap)"); ax.set_ylabel("Frecuencia")
ax.set_title("Distribución bootstrap del índice Cpk del volumen"); ax.legend(fontsize=7); ax.grid(alpha=.3)
plt.tight_layout(); plt.savefig(f"{FIG}/fig12_bootstrap.png", dpi=200); plt.close()

# 9.13 Diagrama de causa y efecto (6M)
fig, ax = plt.subplots(figsize=(10.5, 5.0)); ax.axis("off")
ax.annotate("", xy=(9.0, 2.5), xytext=(-1.6, 2.5), arrowprops=dict(arrowstyle="-|>", lw=2.2, color=AZ))
ax.add_patch(FancyBboxPatch((9.05, 1.9), 1.75, 1.2, boxstyle="round,pad=0.05", fc="#f4b183", ec=AZ))
ax.text(9.92, 2.5, "Botellas fuera de\n495–505 ml\n(volumen variable)", ha="center", va="center", fontsize=8, weight="bold")
ramas = {"Máquina": ["Válvula 3 descalibrada", "Obstrucción de válvula", "Bomba con caídas\nde presión"],
         "Método": ["Velocidad subida\npor pedidos", "Sin procedimiento\nde ajuste", "Muestreo no\nestandarizado"],
         "Mano de obra": ["Operario nuevo\nsin capacitación", "Ajustes «a ojo»"],
         "Material": ["Botellas PET de\ndistinto proveedor", "Tapas con rebaba"],
         "Medición": ["Balanza sin\nverificar", "Tara del envase\nno actualizada"],
         "Medio ambiente": ["Temperatura del\nagua variable", "Cortes de energía"]}
pos = [(0.3, 4.6, 1), (3.3, 4.6, 1), (6.3, 4.6, 1), (0.3, 0.4, -1), (3.3, 0.4, -1), (6.3, 0.4, -1)]
for (cat, causas), (xc, yc, sg) in zip(ramas.items(), pos):
    ax.plot([xc, xc + 1.3], [yc, 2.5], color=AZ, lw=1.5)
    ax.text(xc, yc + 0.2 * sg, cat, ha="center", va="center", fontsize=9, weight="bold", color=AZ)
    for k, ca in enumerate(causas):
        t = (k + 1) / (len(causas) + 1); xx, yy = xc + 1.3 * t, yc + (2.5 - yc) * t
        ax.plot([xx - 0.35, xx], [yy, yy], color=GR, lw=.9)
        ax.text(xx - 0.4, yy, ca, ha="right", va="center", fontsize=7.2)
ax.set_xlim(-1.8, 10.9); ax.set_ylim(0.1, 5.0)
ax.set_title("Diagrama de causa y efecto (6M) de la variación del volumen de llenado", fontsize=10)
plt.tight_layout(); plt.savefig(f"{FIG}/fig13_ishikawa.png", dpi=200); plt.close()

# ----------------------------------------------------------------------------
# 10. Guardar base de datos y resultados
# ----------------------------------------------------------------------------
vol.to_csv(f"{DAT}/V1_volumen_botellas.csv", index=False, encoding="utf-8-sig")
lect.to_csv(f"{DAT}/V2_V3_presion_velocidad.csv", index=False, encoding="utf-8-sig")
att.to_csv(f"{DAT}/V4_V5_inspeccion_atributos.csv", index=False, encoding="utf-8-sig")
ancho.to_csv(f"{DAT}/V1_volumen_subgrupos.csv", index=False, encoding="utf-8-sig")
json.dump(R, open(f"{DAT}/resultados.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1,
          default=lambda o: o.item() if hasattr(o, "item") else str(o))
print(json.dumps(R, ensure_ascii=False, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
