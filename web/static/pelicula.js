/*
 * pelicula.js -- El visor frame por frame de UN billete.
 *
 * Vivia adentro de una pagina propia (/billete/<id>). Ahora lo usa el modal del
 * muro, y esta aca afuera por un motivo concreto: cuando este codigo estuvo
 * copiado en dos pantallas, las dos dibujaron lo mismo de manera distinta y
 * hubo que arreglar cada cosa dos veces. Una sola copia no puede divergir.
 *
 * La imagen es el CUADRO ENTERO; todo lo que se dibuja encima sale del JSON que
 * guardo el detector, no de pixeles quemados en la foto. Por eso las capas se
 * prenden y se apagan, y por eso el dia que haga falta ver otra cosa alcanza
 * con tocar esto en vez de volver a correr el video.
 *
 * Espera encontrar en el documento los mismos ids que tenia aquella pagina
 * (foto, capa, barra, contador, tiras, tiempo, dets, votos, porque, ...) y
 * expone window.Pelicula.montar(billete).
 */

(function(){
  "use strict";
  // =====================================================================
  //  La pelicula de un billete. La imagen es el CUADRO ENTERO; todo lo que
  //  se dibuja encima sale del JSON que guardo el detector, no de pixeles
  //  quemados en la foto. Por eso las capas se pueden prender y apagar, y
  //  por eso el dia que haga falta ver otra cosa alcanza con tocar esta
  //  pagina en vez de volver a correr el video.
  // =====================================================================
  const $ = id => document.getElementById(id);
  const foto = $("foto"), capa = $("capa"), ctx = capa.getContext("2d");
  const barra = $("barra"), contador = $("contador"), tiras = $("tiras"), vacio = $("vacio");
  const COLOR = {contado:"#3ddc84", contando:"#9aa3b2", fallido:"#e5484d"};
  // Los huesos de la mano, en indices de mediapipe.
  const HUESOS = [[0,1],[1,2],[2,3],[3,4],[0,5],[5,6],[6,7],[7,8],[5,9],[9,10],
                  [10,11],[11,12],[9,13],[13,14],[14,15],[15,16],[13,17],
                  [17,18],[18,19],[19,20],[0,17]];
  const PUNTAS = [4,8,12,16,20];

  let billete = null, tira = [], i = 0, timer = null;

  const pesos = n => n === null || n === undefined
    ? "–" : "$" + Number(n).toLocaleString("es-AR");

  // EL VERDE ES UNO SOLO Y ES EL DE ESTE BILLETE.
  //
  // `estado` es un dato del FRAME, no de la película: en modo zona todas las
  // tiras de ese frame llevan el "contado" de la detección que entró, aunque
  // sea de otro billete. Pintarlo verde mostraba el conteo del billete de al
  // lado adentro de esta película -- y eso era exactamente lo que se veía: un
  // billete guardado como $10.000 con el verde encima de un $200.
  //
  // `elegido` sí es de este billete: quiere decir "acá se contó ESTE". Es el
  // único que se pinta.
  const color = det => det.elegido ? COLOR.contado
    : (det.estado === "fallido" ? COLOR.fallido : COLOR.contando);

  function filas(dl, pares){
    dl.innerHTML = "";
    for (const [k, v] of pares){
      const dt = document.createElement("dt"); dt.textContent = k;
      const dd = document.createElement("dd"); dd.textContent = v;
      dl.append(dt, dd);
    }
  }

  // Un checkbox que no existe NO apaga la capa: si una pantalla decide no
  // ofrecer el interruptor, la capa se dibuja. Antes `$("c-zona").checked`
  // hubiera reventado y se habria perdido el overlay entero.
  function caja(id){
    const el = $(id);
    return el ? el.checked : true;
  }

  // ---- dibujo ---------------------------------------------------------
  function dibujar(){
    const r = foto.getBoundingClientRect();
    const p = foto.parentElement.getBoundingClientRect();
    const W = Math.max(1, Math.round(r.width)), H = Math.max(1, Math.round(r.height));
    capa.width = W; capa.height = H;
    capa.style.width = W + "px"; capa.style.height = H + "px";
    capa.style.left = Math.round(r.left - p.left) + "px";
    capa.style.top = Math.round(r.top - p.top) + "px";
    ctx.clearRect(0, 0, W, H);
    const f = tira[i];
    if (!f || !f.datos) return;
    const d = f.datos;

    // LA ZONA, PRIMERO. Va debajo de todo lo demas: es el escenario, no un
    // actor. Dibujada aca y no quemada en la foto por lo mismo que las cajas
    // -- y porque la zona se puede redibujar con el detector andando, asi que
    // cada frame guarda la que estaba vigente cuando se conto ese billete.
    if (caja("c-zona") && (d.zonas || []).length){
      for (const puntos of d.zonas){
        if (!puntos || puntos.length < 3) continue;
        ctx.beginPath();
        puntos.forEach((p, n) => n ? ctx.lineTo(p[0]*W, p[1]*H) : ctx.moveTo(p[0]*W, p[1]*H));
        ctx.closePath();
        ctx.fillStyle = "rgba(59,110,245,.10)";
        ctx.fill();
        ctx.strokeStyle = "rgba(120,170,255,.75)";
        ctx.lineWidth = 2;
        ctx.setLineDash([7, 5]);
        ctx.stroke();
        ctx.setLineDash([]);
        if (caja("c-txt")){
          const alto = puntos.reduce((a, p) => Math.min(a, p[1]), 1);
          const izq = puntos.reduce((a, p) => Math.min(a, p[0]), 1);
          etiqueta("zona de conteo", izq*W + 6, alto*H + 16, "rgba(150,190,255,.95)");
        }
      }
    }

    if (caja("c-det")) for (const det of (d.detecciones || [])){
      const [x1,y1,x2,y2] = det.caja;
      const x = x1*W, y = y1*H, w = (x2-x1)*W, h = (y2-y1)*H;
      const col = color(det);
      if (det.elegido){ ctx.fillStyle = "rgba(61,220,132,.16)"; ctx.fillRect(x,y,w,h); }
      ctx.strokeStyle = col;
      ctx.lineWidth = det.elegido ? 3 : 1.5;
      ctx.strokeRect(x, y, w, h);
      if (caja("c-txt")){
        const txt = (det.clase ? pesos(det.clase) : "?") +
                    (det.conf != null ? "  " + det.conf.toFixed(2) : "");
        etiqueta(txt, x, y - 4, col);
      }
    }

    if (caja("c-manos")) for (const m of (d.manos || [])){
      const cuenta = m.rol === "cuenta";
      const col = cuenta ? "#78dc78" : "rgba(120,220,120,.42)";
      ctx.strokeStyle = col; ctx.lineWidth = cuenta ? 2 : 1;
      for (const [a,b] of HUESOS){
        const pa = m.puntos[a], pb = m.puntos[b];
        if (!pa || !pb) continue;
        ctx.beginPath(); ctx.moveTo(pa[0]*W, pa[1]*H); ctx.lineTo(pb[0]*W, pb[1]*H); ctx.stroke();
      }
      if (cuenta){
        ctx.fillStyle = col;
        for (const k of PUNTAS){
          const p2 = m.puntos[k]; if (!p2) continue;
          ctx.beginPath(); ctx.arc(p2[0]*W, p2[1]*H, 4, 0, 6.2832); ctx.fill();
        }
      }
      if ($("c-txt").checked && m.puntos[0]){
        etiqueta(cuenta ? "cuenta" : "sostiene",
                 m.puntos[0][0]*W + 6, m.puntos[0][1]*H - 6, col);
      }
    }

    // EL ALCANCE. Todo lo que cae adentro de este contorno puede ser elegido;
    // lo de afuera ni se mira. Dibujarlo es la unica forma de discutir la
    // decision: si el billete que se conto estaba lejos y adentro igual, se ve.
    const cuentaMano = (d.manos || []).find(m => m.rol === "cuenta");
    if (caja("c-gesto") && d.alcance_px && cuentaMano){
      ctx.strokeStyle = "rgba(120,180,255,.5)";
      ctx.lineWidth = 1; ctx.setLineDash([3,3]);
      for (const k of PUNTAS){
        const pt = cuentaMano.puntos[k]; if (!pt) continue;
        ctx.beginPath();
        // Elipse y no circulo: x se normaliza por el ancho y el y por el alto,
        // asi que un radio igual en las dos es distinto en pixeles.
        ctx.ellipse(pt[0]*W, pt[1]*H, d.alcance_px*W, d.alcance_px*H, 0, 0, 6.2832);
        ctx.stroke();
      }
      ctx.setLineDash([]);
    }

    if (caja("c-gesto") && d.gesto && (d.manos || []).length === 2){
      const a = d.manos.find(m => m.rol === "sostiene"), b = d.manos.find(m => m.rol === "cuenta");
      if (a && b && a.puntos[0] && b.puntos[0]){
        const col = d.gesto.adentro ? COLOR.contado : "#9aa3b2";
        ctx.strokeStyle = col; ctx.lineWidth = 1.5; ctx.setLineDash([5,4]);
        ctx.beginPath();
        ctx.moveTo(a.puntos[0][0]*W, a.puntos[0][1]*H);
        ctx.lineTo(b.puntos[0][0]*W, b.puntos[0][1]*H);
        ctx.stroke(); ctx.setLineDash([]);
        if ($("c-txt").checked && d.gesto.distancia != null){
          etiqueta(d.gesto.distancia.toFixed(2) + (d.gesto.adentro ? " ✓" : ""),
                   (a.puntos[0][0]+b.puntos[0][0])/2*W + 6,
                   (a.puntos[0][1]+b.puntos[0][1])/2*H - 6, col);
        }
      }
    }
  }

  function etiqueta(txt, x, y, col){
    ctx.font = "600 12px ui-monospace, Menlo, monospace";
    const w = ctx.measureText(txt).width;
    ctx.fillStyle = "rgba(0,0,0,.62)";
    ctx.fillRect(x - 2, y - 13, w + 6, 16);
    ctx.fillStyle = col;
    ctx.fillText(txt, x + 1, y - 1);
  }

  // ---- panel ----------------------------------------------------------
  function panel(f){
    const d = f.datos || {};
    const ul = $("dets");
    ul.innerHTML = "";
    const dets = d.detecciones || [];
    if (!dets.length){
      ul.innerHTML = '<li style="color:var(--muted)">No vio ningún billete en este frame.</li>';
    }
    // Ordenadas por CERCANIA a los dedos: es el primer criterio de la regla,
    // asi que verlas en ese orden deja leer la decision de arriba para abajo.
    const orden = dets.map((det, n) => ({det, n}))
                      .sort((a, b) => (a.det.dist ?? 9) - (b.det.dist ?? 9));
    orden.forEach(({det}) => {
      const li = document.createElement("li");
      const lejos = d.alcance != null && det.dist != null && det.dist > d.alcance;
      li.className = (det.elegido ? "elegida " : "") + (lejos ? "fuera" : "");
      const col = color(det);
      li.innerHTML = '<span class="punto" style="background:' + col + '"></span>' +
        (det.clase ? pesos(det.clase) : "?") +
        (det.elegido ? " · elegido" : (lejos ? " · fuera de alcance" : "")) +
        '<span class="val">' +
        'd ' + (det.dist != null ? det.dist.toFixed(2) : "–") +
        ' · a ' + (det.area != null ? det.area.toFixed(3) : "–") +
        ' · c ' + (det.conf != null ? det.conf.toFixed(2) : "–") +
        '</span>';
      ul.appendChild(li);
    });
    const nota = porqueGano(dets, d);
    if (nota){
      const li = document.createElement("li");
      li.innerHTML = '<span class="nota">' + nota + '</span>';
      ul.appendChild(li);
    }

    const g = d.gesto || {};
    const manos = d.manos || [];
    filas($("detalle-manos"), [
      ["Manos vistas", manos.length],
      ["Sostiene", manos.some(m => m.rol === "sostiene") ? "sí" : "no"],
      ["Cuenta", manos.some(m => m.rol === "cuenta") ? "sí" : "no"],
      ["Distancia", g.distancia != null ? g.distancia.toFixed(3) : "–"],
      ["Umbral entra / sale", (g.entra ?? "–") + " / " + (g.sale ?? "–")],
      ["Gesto disparado", g.adentro ? "sí" : "no"],
      ["Fuera de zona", d.fuera_de_zona ?? "–"],
      ["Frame del video", f.frame ?? "–"],
      ["Segundo", f.t != null ? f.t.toFixed(2) + " s" : "–"],
    ]);
  }

  // Reproduce en la pantalla la MISMA regla que corrio el detector, para que
  // la decision se pueda discutir y no solo leer: primero se descarta lo que
  // esta fuera del alcance de los dedos, y de lo que queda gana el MAS GRANDE.
  function porqueGano(dets, d){
    if (!dets.length) return "";
    const cerca = dets.filter(x => d.alcance == null || x.dist == null || x.dist <= d.alcance);
    const elegido = dets.find(x => x.elegido);
    // MODO ZONA: no hay mano que elija, elige la zona. La regla de los dedos
    // no corrió en esta corrida, así que explicarla sería inventar.
    if (!(d.manos || []).length && (d.zonas || []).length){
      if (!elegido) return "En este frame no entró ningún billete a la zona. " +
        "Estos son los frames que <b>votan la denominación</b>: los de afuera, " +
        "donde el billete se ve entero, y unos pocos de después de entrar.";
      return "<b>Acá entró a la zona</b>, y acá subió el contador. Cuánto vale " +
        "no lo decide este frame solo --es el más movido de todos--: lo votan " +
        "los de alrededor.";
    }
    if (!elegido) return "No eligió ninguna: o no había mano que cuenta, o " +
                          "ninguna detección entró en el alcance de los dedos.";
    const masCerca = cerca.slice().sort((a,b) => (a.dist ?? 9) - (b.dist ?? 9))[0];
    let txt = "Ganó <b>" + (elegido.clase ? pesos(elegido.clase) : "?") +
      "</b> por ser la <b>más grande</b> de las " + cerca.length +
      " que estaban al alcance (a " + (elegido.area ?? 0).toFixed(3) + ").";
    if (masCerca && masCerca !== elegido){
      txt += " La <b>más cercana a los dedos</b> era " +
        (masCerca.clase ? pesos(masCerca.clase) : "?") +
        ", a d " + (masCerca.dist ?? 0).toFixed(2) + " contra d " +
        (elegido.dist ?? 0).toFixed(2) + " — la regla la descartó por ser más chica.";
    }
    return txt;
  }

  // Lo que voto cada frame de la tira, junto. Es el conteo que despues decide
  // la denominacion, y es donde se ve si la eleccion estuvo estable o saltando
  // entre dos billetes.
  function votos(){
    const cuenta = new Map();
    let conDatos = 0;
    for (const f of tira){
      const e = (f.datos && (f.datos.detecciones || []).find(x => x.elegido)) || null;
      if (!f.datos) continue;
      conDatos++;
      const k = e && e.clase ? e.clase : "(ninguno)";
      cuenta.set(k, (cuenta.get(k) || 0) + 1);
    }
    const ul = $("votos");
    ul.innerHTML = "";
    if (!conDatos){ ul.innerHTML = '<li style="color:var(--muted)">Sin datos guardados.</li>'; return; }
    [...cuenta.entries()].sort((a,b) => b[1] - a[1]).forEach(([k, n]) => {
      const li = document.createElement("li");
      const pct = Math.round(n * 100 / conDatos);
      li.innerHTML = (k === "(ninguno)" ? "ninguno" : pesos(k)) +
        '<span class="barra" style="width:' + Math.max(4, pct) + 'px"></span>' +
        '<span class="val">' + n + ' / ' + conDatos + '  ·  ' + pct + '%</span>';
      ul.appendChild(li);
    });
  }

  // Una marca por frame, del color de lo que eligio. Un billete bien contado
  // es una banda de un solo color; dos colores alternados son dos billetes
  // peleandose la misma tira.
  const PALETA = ["#3ddc84","#f5a524","#3b6ef5","#e5484d","#a78bfa","#22d3ee"];
  function lineaDeTiempo(){
    const caja = $("tiempo");
    caja.innerHTML = "";
    const colores = new Map();
    tira.forEach((f, n) => {
      const e = (f.datos && (f.datos.detecciones || []).find(x => x.elegido)) || null;
      const k = e && e.clase ? e.clase : null;
      if (k && !colores.has(k)) colores.set(k, PALETA[colores.size % PALETA.length]);
      const s = document.createElement("span");
      s.style.background = k ? colores.get(k) : "#232833";
      s.title = "Frame " + (f.frame ?? n) + " · " + (k ? pesos(k) : "sin elección");
      s.addEventListener("click", () => mostrar(n));
      caja.appendChild(s);
    });
  }

  function mostrar(n){
    if (!tira.length) return;
    i = Math.max(0, Math.min(n, tira.length - 1));
    const f = tira[i];
    foto.src = f.url || ("/tira/" + f.foto);
    foto.hidden = false;
    barra.value = i;
    contador.textContent = (i + 1) + " / " + tira.length;
    $("anterior").disabled = i === 0;
    $("siguiente").disabled = i === tira.length - 1;
    panel(f);
    for (const b of tiras.children) b.classList.toggle("actual", Number(b.dataset.i) === i);
    [...$("tiempo").children].forEach((s, n) => s.classList.toggle("actual", n === i));
  }

  function reproducir(){
    if (timer){ clearInterval(timer); timer = null; $("play").innerHTML = "&#9654;"; return; }
    $("play").innerHTML = "&#10073;&#10073;";
    timer = setInterval(() => {
      if (i >= tira.length - 1){ mostrar(0); } else { mostrar(i + 1); }
    }, 350);
  }

  // Los vecinos por id. Si no hay, el boton queda apagado en vez de
  // desaparecer: un boton que se va mueve todo lo demas de lugar.
  function porque(b){
    const p = [];
    p.push("Se contó en el <b>frame " + (b.video_frame ?? "–") + "</b>" +
      (b.video_time_sec != null ? " (segundo " + b.video_time_sec.toFixed(2) + ")" : "") + ".");
    if (b.voto != null){
      p.push("La denominación salió por votación: <b>" + b.voto + "%</b> de <b>" +
        b.frames + " frames</b> dijeron <b>" + pesos(b.importe) + "</b>.");
    }
    if (b.estado === "doubtful"){
      p.push("Quedó <b>dudoso</b>: se cuenta igual, lo que no está claro es cuánto vale.");
    } else if (b.estado === "unreadable"){
      p.push("La <b>serie no se pudo leer</b>. Se cuenta igual.");
    }
    if (!tira.length){
      p.push("<b>No hay película guardada</b> para este billete. Se guarda en " +
             "modo gesto y en modo zona; los contados en modo línea o track no " +
             "la tienen.");
    } else if (tira.length && !tira.some(f => f.datos)){
      p.push("Hay fotos pero sin datos de qué vio el detector: son de antes de " +
             "que se guardara la película. Corré <code>migrar.bat</code> y volvé a contar.");
    }
    $("porque").innerHTML = p.join(" ");
  }

  // ---- entrada ---------------------------------------------------------
  // Antes esto era una pagina que pedia su billete al cargar. Ahora el modal
  // del muro le pasa el billete ya pedido: es el MISMO visor, en otro lugar.
  function montar(b){
    billete = b;
    tira = b.tira || [];
    i = 0;
    if (timer){ clearInterval(timer); timer = null; $("play").innerHTML = "&#9654;"; }
    tiras.innerHTML = "";
    $("tiempo").innerHTML = "";
    // NO se borra lo que ya se esta viendo. El modal abre con la miniatura del
    // muro --que ya esta en memoria, o sea instantanea-- y esto la reemplaza
    // recien cuando llega la pelicula. Antes tapaba con un "Cargando..." una
    // imagen que ya se veia perfecto, y el reemplazo dejaba el cuadro negro
    // hasta que bajara el primer frame.
    filas($("detalle-billete"), [
      ["Denominación", pesos(b.importe)],
      ["Voto", b.voto != null ? b.voto + " %" : "–"],
      ["Confianza", b.conf != null ? b.conf + " %" : "–"],
      ["Frames leídos", b.frames ?? "–"],
      ["Serie", b.serie || "–"],
      ["Zona", b.zona || "–"],
      ["Referencia", b.track_ref ?? "–"],
    ]);
    porque(b);
    $("btn-porque").disabled = false;
    if (!tira.length){
      if (b.foto){
        foto.src = "/snapshots/" + b.foto; foto.hidden = false; vacio.hidden = true;
      } else {
        // Sin pelicula Y sin foto no hay NADA que mirar: ahi si va el cartel.
        foto.hidden = true; vacio.hidden = false;
        vacio.textContent = "Este billete no tiene foto ni película guardada. " +
          "Se contó igual: la fila del conteo es lo que no se pierde.";
      }
      barra.disabled = true; $("play").disabled = true;
      $("anterior").disabled = true; $("siguiente").disabled = true;
      $("contador").textContent = "–";
      return;
    }
    vacio.hidden = true;
    barra.max = tira.length - 1;
    barra.value = 0;
    barra.disabled = false;
    $("play").disabled = false;
    tira.forEach((f, n) => {
      const b2 = document.createElement("button");
      b2.dataset.i = n;
      b2.title = "Frame " + (f.frame ?? n);
      b2.innerHTML = '<img src="' + (f.url || ("/tira/" + f.foto)) + '" alt="" loading="lazy">';
      b2.addEventListener("click", () => mostrar(n));
      tiras.appendChild(b2);
    });
    votos();
    lineaDeTiempo();
    mostrar(0);
  }

  // ---- el modal de "por que se conto" ---------------------------------
  function info(abierto){
    $("modal-info").hidden = !abierto;
  }
  $("btn-porque").addEventListener("click", () => info(true));
  $("cerrar-info").addEventListener("click", () => info(false));
  $("modal-info").addEventListener("click", ev => {
    // Click en el fondo cierra; click adentro de la caja, no.
    if (ev.target === $("modal-info")) info(false);
  });

  foto.addEventListener("load", dibujar);
  window.addEventListener("resize", dibujar);
  for (const id of ["c-det","c-manos","c-gesto","c-txt","c-zona"]){
    const el = $(id);
    if (el) el.addEventListener("change", dibujar);
  }
  $("anterior").addEventListener("click", () => mostrar(i - 1));
  $("siguiente").addEventListener("click", () => mostrar(i + 1));
  $("play").addEventListener("click", reproducir);
  barra.addEventListener("input", () => mostrar(Number(barra.value)));
  // Las teclas las ata el muro: este modulo no sabe --ni tiene por que
  // saber-- si esta adentro de un modal o de una pagina.
  window.Pelicula = {
    montar: montar,
    dibujar: dibujar,
    info: info,
    paso: (n) => mostrar(i + n),
    play: reproducir,
    infoAbierta: () => !$("modal-info").hidden,
  };
})();
