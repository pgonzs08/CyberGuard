import { describe, it, expect, vi, beforeEach } from 'vitest';
import {
  getConversations,
  createConversation,
  getConversation,
  sendMessage,
} from '../../src/services/conversationsService';

describe('conversationsService', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('getConversations fetches GET /api/conversaciones/ and formats last_msg timetag', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        conversations: [
          {
            id: 'conv-1',
            name: 'Auditoría Perimetral',
            creation_date: '09 Dic',
            last_msg: {
              id: 'm1',
              role: 'assistant',
              content: 'Resumen de **CVE-2024-21626**',
              timetag: '2026-12-09T10:15:00', // Sin 'Z' (formato Mongo)
            },
          },
          {
            id: 'conv-2',
            name: 'Sesión vacía',
            creation_date: '10 Dic',
            last_msg: null,
          },
        ],
      }),
    });
    vi.stubGlobal('fetch', fetchMock);

    const list = await getConversations();

    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(fetchMock).toHaveBeenCalledWith('/api/conversaciones/', expect.any(Object));
    expect(list).toHaveLength(2);
    expect(list[0].id).toBe('conv-1');
    expect(list[0].last_msg?.content).toContain('CVE-2024-21626');
    // timetag ISO formateado como hora local (ej. 10:15 o equivalente según zona)
    expect(list[0].last_msg?.timetag).toMatch(/\d{1,2}:\d{2}/);
    expect(list[1].last_msg).toBeNull();
  });

  it('createConversation sends POST /api/conversaciones/ without body and maps response', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        id: 'conv-new-42',
        mensaje: 'Conversación creada correctamente.',
      }),
    });
    vi.stubGlobal('fetch', fetchMock);

    const result = await createConversation();

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/conversaciones/',
      expect.objectContaining({ method: 'POST' })
    );
    expect(result).toEqual({
      conversacion_id: 'conv-new-42',
      mensaje: 'Conversación creada correctamente.',
    });
  });

  it('getConversation fetches GET /api/conversaciones/{id}?limite=N with URL encoding', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        conversacion_id: 'conv/special 1',
        historial: [
          {
            id: 'm1',
            role: 'user',
            content: 'Analiza T1059.001',
            timetag: '2026-12-09T12:00:00Z',
          },
        ],
      }),
    });
    vi.stubGlobal('fetch', fetchMock);

    const conv = await getConversation('conv/special 1', 15);

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/conversaciones/conv%2Fspecial%201?limite=15',
      expect.any(Object)
    );
    expect(conv.id).toBe('conv/special 1');
    expect(conv.content).toHaveLength(1);
    expect(conv.content[0].content).toBe('Analiza T1059.001');
  });

  it('sendMessage sends POST /api/conversaciones/{id} with JSON content and returns agent Message', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        conversacion_id: 'conv-1',
        respuesta_agente: {
          id: 'm-bot-1',
          role: 'assistant',
          content: 'Vector confirmado en **CVE-2023-4966**',
          timetag: '2026-12-09T14:30:00Z',
        },
      }),
    });
    vi.stubGlobal('fetch', fetchMock);

    const msg = await sendMessage('Evalúa Citrix Bleed', 'conv-1');

    expect(fetchMock).toHaveBeenCalledWith(
      '/api/conversaciones/conv-1',
      expect.objectContaining({
        method: 'POST',
        headers: expect.objectContaining({ 'Content-Type': 'application/json' }),
        body: JSON.stringify({ content: 'Evalúa Citrix Bleed' }),
      })
    );
    expect(msg.id).toBe('m-bot-1');
    expect(msg.role).toBe('assistant');
    expect(msg.content).toContain('CVE-2023-4966');
  });

  it('throws descriptive error with HTTP status code on non-ok response', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: false,
        status: 503,
      })
    );

    await expect(getConversations()).rejects.toThrow(
      'Error al recuperar conversaciones. Código HTTP: 503'
    );
  });
});
