import 'dotenv/config';
import express from 'express';
import { rateLimit } from 'express-rate-limit';
import path from 'path';
import { fileURLToPath } from 'url';
import { GoogleGenAI, Type } from '@google/genai';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

const app = express();
app.use(express.json({ limit: '2mb' }));

// ---- Rate-limit de la API ----
// Límite general para todos los endpoints /api.
const apiLimiter = rateLimit({
  windowMs: 15 * 60 * 1000, // 15 minutos
  limit: 100, // peticiones por IP y ventana
  standardHeaders: 'draft-7',
  legacyHeaders: false,
  message: { error: 'Demasiadas peticiones. Inténtalo de nuevo más tarde.' },
});

// Límite más estricto para los endpoints que consultan el modelo de IA.
const aiLimiter = rateLimit({
  windowMs: 60 * 1000, // 1 minuto
  limit: 10, // peticiones por IP y ventana
  standardHeaders: 'draft-7',
  legacyHeaders: false,
  message: { error: 'Demasiadas consultas al modelo. Espera un momento antes de reintentar.' },
});

app.use('/api', apiLimiter);

function getAiClient(): GoogleGenAI {
  const apiKey = process.env.GEMINI_API_KEY;
  if (!apiKey) {
    throw new Error('GEMINI_API_KEY no está configurada en el entorno del servidor.');
  }
  return new GoogleGenAI({
    apiKey,
    httpOptions: {
      headers: {
        'User-Agent': 'aistudio-build',
      },
    },
  });
}

// ---- Almacén de conversaciones (contrato FastAPI /api/conversaciones) ----
interface StoredMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  timetag: string; // ISO 8601
}

interface StoredConversation {
  id: string;
  name: string;
  owner: string;
  creation_date: string;
  messages: StoredMessage[];
}

const conversationsStore: StoredConversation[] = [
  {
    id: 'conv-1',
    name: 'Auditoría Perimetral Q4',
    owner: 'Operador Red Team',
    creation_date: '09 Dic',
    messages: [
      {
        id: 'm1',
        role: 'user',
        content:
          'Iniciad reconocimiento sobre el clúster `api-edge-prod`. Revisad si el runtime de contenedores es vulnerable a **CVE-2024-21626** y verificad acceso inicial vía **CVE-2023-4966**.',
        timetag: '2026-12-09T10:12:00Z',
      },
      {
        id: 'm2',
        role: 'assistant',
        content:
          '### Hallazgos de superficie perimetral (Agente Recon)\n\nSe detectó un balanceador NetScaler ADC sin parchear expuesto en `443/tcp`:\n- **Vector crítico:** **CVE-2023-4966** (Citrix Bleed) permite volcado de memoria con tokens de sesión activos.\n- **Táctica asociada:** **T1190** (Exploit Public-Facing Application) para acceso inicial sin credenciales.\n\n```bash\ncurl -sk https://api-edge-prod/oauth/idp/.well-known/openid-configuration\n```',
        timetag: '2026-12-09T10:12:18Z',
      },
      {
        id: 'm3',
        role: 'assistant',
        content:
          '### Evaluación de escalada en contenedores (Agente Exploit)\n\nConfirmado `runc v1.1.11` en los nodos worker. La condición **CVE-2024-21626** es explotable mediante `WORKDIR /proc/self/fd/8`.\n\nTras el escape del contenedor, el playbook sugiere ejecución por script (**T1059.001**) y persistencia mínima para validar impacto de auditoría.',
        timetag: '2026-12-09T10:13:05Z',
      },
    ],
  },
  {
    id: 'conv-2',
    name: 'Escalada en Cluster K8s',
    owner: 'Operador Red Team',
    creation_date: '08 Dic',
    messages: [
      {
        id: 'm4',
        role: 'user',
        content:
          'Evaluad movimiento lateral desde el pod `worker-ingest` usando credenciales montadas y mapead las técnicas según **T1078**.',
        timetag: '2026-12-08T18:38:00Z',
      },
      {
        id: 'm5',
        role: 'assistant',
        content:
          '### Mapeo táctico de movimiento lateral (Agente MITRE)\n\nEl ServiceAccount montado tiene permisos `cluster-admin` heredados:\n- **T1078** (Valid Accounts): Reutilización de token JWT de servicio.\n- **CVE-2024-21626**: Riesgo adicional de escape directo al host.',
        timetag: '2026-12-08T18:40:00Z',
      },
    ],
  },
  {
    id: 'conv-3',
    name: 'Phishing & Movimiento Lateral',
    owner: 'Operador Red Team',
    creation_date: '06 Dic',
    messages: [
      {
        id: 'm6',
        role: 'user',
        content:
          'Generad payload de PowerShell ofuscado para validación de EDR bajo **T1059.001**.',
        timetag: '2026-12-06T11:14:00Z',
      },
      {
        id: 'm7',
        role: 'assistant',
        content:
          'Simulación preparada bajo **T1059.001** con telemetría controlada para verificar alertas en el SIEM corporativo.',
        timetag: '2026-12-06T11:15:00Z',
      },
    ],
  },
];

// Proxy opcional hacia un backend FastAPI externo si BACKEND_API_URL está definido
async function proxyToExternalBackend(
  req: express.Request,
  res: express.Response
): Promise<boolean> {
  const externalBase = process.env.BACKEND_API_URL?.replace(/\/$/, '');
  if (!externalBase) return false;

  try {
    const targetUrl = `${externalBase}${req.originalUrl.replace(/^\/api/, '')}`;
    const response = await fetch(targetUrl, {
      method: req.method,
      headers: req.method === 'POST' ? { 'Content-Type': 'application/json' } : undefined,
      body: req.method === 'POST' && req.body ? JSON.stringify(req.body) : undefined,
    });
    const text = await response.text();
    res.status(response.status);
    res.type(response.headers.get('content-type') || 'application/json');
    res.send(text);
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : 'Error de conexión con backend externo.';
    res.status(502).json({ error: message });
  }
  return true;
}

/** GET /api/conversaciones/ */
app.get('/api/conversaciones', async (req, res) => {
  if (await proxyToExternalBackend(req, res)) return;

  const summaries = conversationsStore.map((conv) => ({
    id: conv.id,
    name: conv.name,
    creation_date: conv.creation_date,
    last_msg: conv.messages.length > 0 ? conv.messages[conv.messages.length - 1] : null,
  }));
  res.json({ conversations: summaries });
});

/** POST /api/conversaciones/ */
app.post('/api/conversaciones', async (req, res) => {
  if (await proxyToExternalBackend(req, res)) return;

  const idx = conversationsStore.length + 1;
  const id = `conv-${Date.now()}`;
  const nowDate = new Date();
  const creationDate = nowDate.toLocaleDateString('es-ES', {
    day: '2-digit',
    month: 'short',
  });

  const newConv: StoredConversation = {
    id,
    name: `Auditoría Red Team #${idx}`,
    owner: 'Operador Red Team',
    creation_date: creationDate,
    messages: [
      {
        id: `m-${Date.now()}`,
        role: 'assistant',
        content:
          'Sesión iniciada. Indica el objetivo o cita un **CVE** / **MITRE ATT&CK** (ej. **CVE-2024-21626** o **T1190**) para comenzar.',
        timetag: nowDate.toISOString(),
      },
    ],
  };

  conversationsStore.unshift(newConv);
  res.status(201).json({
    id: newConv.id,
    mensaje: 'Conversación creada correctamente.',
  });
});

/** GET /api/conversaciones/:conversacion_id?limite=N */
app.get('/api/conversaciones/:conversacion_id', async (req, res) => {
  if (await proxyToExternalBackend(req, res)) return;

  const { conversacion_id } = req.params;
  const limite = Number(req.query.limite) || 20;
  const conv = conversationsStore.find((c) => c.id === conversacion_id);

  if (!conv) {
    res.status(404).json({ error: `Conversación ${conversacion_id} no encontrada.` });
    return;
  }

  res.json({
    conversacion_id: conv.id,
    historial: conv.messages.slice(-limite),
  });
});

/** POST /api/conversaciones/:conversacion_id */
app.post('/api/conversaciones/:conversacion_id', aiLimiter, async (req, res) => {
  if (await proxyToExternalBackend(req, res)) return;

  const { conversacion_id } = req.params;
  const { content } = req.body as { content?: string };
  const cleanContent = (content || '').trim();

  if (!cleanContent) {
    res.status(400).json({ error: 'El contenido del mensaje no puede estar vacío.' });
    return;
  }

  const conv = conversationsStore.find((c) => c.id === conversacion_id);
  if (!conv) {
    res.status(404).json({ error: `Conversación ${conversacion_id} no encontrada.` });
    return;
  }

  try {
    const ai = getAiClient();
    const userMsg: StoredMessage = {
      id: `m-${Date.now()}`,
      role: 'user',
      content: cleanContent,
      timetag: new Date().toISOString(),
    };

    const transcript = [...conv.messages, userMsg]
      .slice(-12)
      .map((m) => `[${m.role === 'user' ? 'Operador Red Team' : 'Agente CyberGuard'}]: ${m.content}`)
      .join('\n\n');

    const response = await ai.models.generateContent({
      model: 'gemini-4-hydrogen',
      contents: `Historial de la sesión de auditoría Red Team:\n\n${transcript}\n\nGenera la siguiente respuesta técnica del agente correspondiente.`,
      config: {
        systemInstruction: `Eres el sistema multiagente de CyberGuard, una plataforma de auditoría ofensiva autorizada (Red Team Ops).
Responde siempre en español técnico preciso, conciso y estructurado en Markdown (usa encabezados ###, listas con -, negritas **...** y bloques de código \`\`\` cuando aporte comandos de verificación o diagnóstico).
Elige el agente especialista más adecuado según la consulta (Agente Recon, Agente Exploit o Agente MITRE) e indícalo brevemente en el encabezado.
Cuando menciones vulnerabilidades o técnicas relevantes, cita identificadores exactos en formato CVE-YYYY-NNNN (por ejemplo CVE-2024-21626, CVE-2023-4966, CVE-2024-3094) o códigos MITRE ATT&CK en formato TXXXX o TXXXX.XXX (por ejemplo T1190, T1059.001, T1078) para que queden enlazados automáticamente en la interfaz.`,
        responseMimeType: 'application/json',
        responseSchema: {
          type: Type.OBJECT,
          properties: {
            reply: {
              type: Type.STRING,
              description: 'Respuesta completa en Markdown en español técnico.',
            },
          },
          required: ['reply'],
        },
      },
    });

    const parsed = JSON.parse((response.text ?? '{}').trim()) as { reply?: string };
    const assistantMsg: StoredMessage = {
      id: `m-${Date.now() + 1}`,
      role: 'assistant',
      content: parsed.reply || 'No se pudo generar contenido para esta consulta.',
      timetag: new Date().toISOString(),
    };

    conv.messages.push(userMsg, assistantMsg);

    res.json({
      conversacion_id: conv.id,
      respuesta_agente: assistantMsg,
    });
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : 'Error interno al consultar el modelo.';
    const status = message.includes('GEMINI_API_KEY') ? 500 : 502;
    res.status(status).json({ error: message });
  }
});

// ---- Endpoints de CVE/ATT&CK y Reportes ----

app.post('/api/cve-lookup', aiLimiter, async (req, res) => {
  try {
    const { query } = req.body as { query?: string };
    const cleanQuery = (query || '').trim();
    if (!cleanQuery) {
      res.status(400).json({ error: 'Introduce un identificador CVE o técnica MITRE ATT&CK.' });
      return;
    }

    const ai = getAiClient();
    const response = await ai.models.generateContent({
      model: 'gemini-4-hydrogen',
      contents: `Genera la ficha técnica de inteligencia de amenazas para: "${cleanQuery}".`,
      config: {
        systemInstruction: `Eres un analista de inteligencia de amenazas para CyberGuard.
Genera una ficha técnica estructurada en español sobre el CVE o técnica MITRE ATT&CK solicitada.
Si la consulta es un CVE (CVE-XXXX-XXXX), usa kind="cve", tag entre "CRÍTICA", "ALTA", "MEDIA" o "BAJA", score en formato "CVSS X.X", y vector CVSS:3.1/...
Si es una técnica MITRE ATT&CK (TXXXX o TXXXX.XXX) o consulta táctica, usa kind="attack", tag con la táctica principal (ej. "Execution", "Initial Access", "Privilege Escalation", "Persistence", "Defense Evasion"), score="MITRE ATT&CK", y vector con "Táctica: ... · Plataformas: ...".
Incluye hasta 2-3 identificadores relacionados reales en formato CVE-XXXX-XXXX o TXXXX[.XXX].`,
        responseMimeType: 'application/json',
        responseSchema: {
          type: Type.OBJECT,
          properties: {
            id: { type: Type.STRING },
            kind: { type: Type.STRING, description: 'Debe ser "cve" o "attack".' },
            title: { type: Type.STRING },
            tag: { type: Type.STRING },
            score: { type: Type.STRING },
            vector: { type: Type.STRING },
            summary: { type: Type.STRING },
            mechanism: { type: Type.STRING },
            mitigation: { type: Type.STRING },
            related: {
              type: Type.ARRAY,
              items: { type: Type.STRING },
            },
          },
          required: ['id', 'kind', 'title', 'tag', 'score', 'vector', 'summary', 'mechanism', 'mitigation', 'related'],
        },
      },
    });

    const rawText = (response.text ?? '{}').trim();
    const parsed = JSON.parse(rawText);
    res.json({
      ...parsed,
      kind: parsed.kind === 'cve' ? 'cve' : 'attack',
      related: Array.isArray(parsed.related) ? parsed.related : [],
    });
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : 'Error al consultar la ficha de amenaza.';
    res.status(502).json({ error: message });
  }
});

app.post('/api/report-compile', aiLimiter, async (req, res) => {
  try {
    const { title, style, conversations } = req.body as {
      title?: string;
      style?: string;
      conversations?: Array<{
        title: string;
        cves: string[];
        tactics: string[];
        summary: string;
        remediation: string;
      }>;
    };

    if (!Array.isArray(conversations) || conversations.length === 0) {
      res.status(400).json({ error: 'Selecciona al menos una conversación para sintetizar el informe.' });
      return;
    }

    const ai = getAiClient();
    const response = await ai.models.generateContent({
      model: 'gemini-4-hydrogen',
      contents: `Título del informe: ${title || 'Informe de Auditoría Red Team'}
Plantilla y tono solicitado: ${style || 'Técnico'}
Sesiones de auditoría seleccionadas:
${JSON.stringify(conversations, null, 2)}`,
      config: {
        systemInstruction: `Eres el compilador de entregables Red Team de CyberGuard.
Redacta una síntesis ejecutiva en español adaptada estrictamente al tono solicitado ("Ejecutivo", "Técnico" o "Cumplimiento") basándote únicamente en las sesiones proporcionadas.
Debe ser un párrafo conciso y accionable (2-4 frases) sin inventar datos ni CVEs no presentes en las sesiones.`,
        responseMimeType: 'application/json',
        responseSchema: {
          type: Type.OBJECT,
          properties: {
            executiveNarrative: { type: Type.STRING },
          },
          required: ['executiveNarrative'],
        },
      },
    });

    const parsed = JSON.parse((response.text ?? '{}').trim()) as { executiveNarrative?: string };
    res.json({ executiveNarrative: parsed.executiveNarrative || '' });
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : 'Error al compilar síntesis con IA.';
    res.status(502).json({ error: message });
  }
});

async function startServer() {
  const port = Number(process.env.PORT) || 3000;

  if (process.env.NODE_ENV !== 'production') {
    const { createServer: createViteServer } = await import('vite');
    const vite = await createViteServer({
      server: { middlewareMode: true },
      appType: 'spa',
    });
    app.use(vite.middlewares);
  } else {
    const distDir = path.resolve(__dirname, 'dist');
    app.use(express.static(distDir));
    // Limita el fallback SPA, que lee index.html del disco en cada petición.
    const spaFallbackLimiter = rateLimit({
      windowMs: 15 * 60 * 1000, // 15 minutos
      limit: 300, // peticiones por IP y ventana
      standardHeaders: 'draft-7',
      legacyHeaders: false,
    });
    app.get('*', spaFallbackLimiter, (_req, res) => {
      res.sendFile(path.join(distDir, 'index.html'));
    });
  }

  app.listen(port, '0.0.0.0', () => {
    console.log(`CyberGuard server listening on http://0.0.0.0:${port}`);
  });
}

startServer();
