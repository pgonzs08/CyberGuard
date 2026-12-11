import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, fireEvent, waitFor } from '@testing-library/react';
import { CyberguardChatPage } from '../../src/pages/CyberguardChatPage';

const MOCK_SUMMARIES = [
  {
    id: 'conv-1',
    name: 'Auditoría Perimetral Q4',
    creation_date: '09 Dic',
    last_msg: {
      id: 'm2',
      role: 'assistant',
      content: 'Revisa **CVE-2024-21626** en los nodos worker.',
      timetag: '2026-12-09T10:15:00Z',
    },
  },
  {
    id: 'conv-2',
    name: 'Escalada en Cluster K8s',
    creation_date: '08 Dic',
    last_msg: null,
  },
];

describe('CyberguardChatPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
  });

  it('loads conversations and active chat history from backend, and links CVE citations', async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string) => {
      if (url === '/api/conversaciones/') {
        return {
          ok: true,
          json: async () => ({ conversations: MOCK_SUMMARIES }),
        };
      }
      if (url === '/api/conversaciones/conv-1?limite=20') {
        return {
          ok: true,
          json: async () => ({
            conversacion_id: 'conv-1',
            historial: [
              {
                id: 'm1',
                role: 'user',
                content: 'Revisa el runtime de contenedores',
                timetag: '2026-12-09T10:14:00Z',
              },
              {
                id: 'm2',
                role: 'assistant',
                content: 'Detectado **CVE-2024-21626** en `runc`.',
                timetag: '2026-12-09T10:15:00Z',
              },
            ],
          }),
        };
      }
      throw new Error(`Unexpected fetch URL: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    const onNavigate = vi.fn();
    render(
      <CyberguardChatPage onNavigate={onNavigate} isDark={true} onToggleTheme={vi.fn()} />
    );

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Auditoría Perimetral Q4' })
    ).toBeInTheDocument();
    expect(await screen.findByText('Revisa el runtime de contenedores')).toBeInTheDocument();

    const cveLink = await screen.findByRole('button', { name: 'CVE-2024-21626' });
    fireEvent.click(cveLink);
    expect(onNavigate).toHaveBeenCalledWith('cve', 'CVE-2024-21626');
  });

  it('filters sidebar conversations and collapses/expands the sidebar drawer', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockImplementation(async (url: string) => {
        if (url === '/api/conversaciones/') {
          return { ok: true, json: async () => ({ conversations: MOCK_SUMMARIES }) };
        }
        return {
          ok: true,
          json: async () => ({ conversacion_id: 'conv-1', historial: [] }),
        };
      })
    );

    render(<CyberguardChatPage onNavigate={vi.fn()} isDark={true} onToggleTheme={vi.fn()} />);

    await screen.findByRole('heading', { level: 1, name: 'Auditoría Perimetral Q4' });

    const searchInput = screen.getByLabelText('Buscar conversaciones');
    fireEvent.change(searchInput, { target: { value: 'K8s' } });

    expect(screen.getByText('Escalada en Cluster K8s')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Auditoría Perimetral Q4/i })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Contraer panel de conversaciones' }));
    expect(screen.queryByLabelText('Historial de conversaciones')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Desplegar panel de conversaciones' }));
    expect(screen.getByLabelText('Historial de conversaciones')).toBeInTheDocument();
  });

  it('sends a message to backend and appends agent reply, and supports Markdown preview', async () => {
    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === '/api/conversaciones/' && (!init?.method || init.method === 'GET')) {
        return { ok: true, json: async () => ({ conversations: MOCK_SUMMARIES }) };
      }
      if (url === '/api/conversaciones/conv-1' && (!init?.method || init.method === 'GET')) {
        return { ok: true, json: async () => ({ conversacion_id: 'conv-1', historial: [] }) };
      }
      if (url === '/api/conversaciones/conv-1?limite=20') {
        return { ok: true, json: async () => ({ conversacion_id: 'conv-1', historial: [] }) };
      }
      if (url === '/api/conversaciones/conv-1' && init?.method === 'POST') {
        return {
          ok: true,
          json: async () => ({
            conversacion_id: 'conv-1',
            respuesta_agente: {
              id: 'm-reply',
              role: 'assistant',
              content: 'Mapeado a técnica **T1059.001**.',
              timetag: '2026-12-09T11:00:00Z',
            },
          }),
        };
      }
      throw new Error(`Unexpected call: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<CyberguardChatPage onNavigate={vi.fn()} isDark={true} onToggleTheme={vi.fn()} />);

    const textarea = await screen.findByPlaceholderText(/Escribe instrucciones para los agentes/i);
    await waitFor(() => expect(textarea).not.toBeDisabled());

    fireEvent.change(textarea, { target: { value: 'Analiza vector PowerShell' } });
    fireEvent.click(screen.getByRole('button', { name: 'Vista previa' }));
    expect(screen.getAllByText('Analiza vector PowerShell').length).toBeGreaterThanOrEqual(1);

    fireEvent.click(screen.getByRole('button', { name: 'Enviar' }));

    expect(await screen.findByRole('button', { name: 'T1059.001' })).toBeInTheDocument();
  });

  it('creates a new conversation via backend and rolls back optimistic message on send error', async () => {
    let summaries = [...MOCK_SUMMARIES];

    const fetchMock = vi.fn().mockImplementation(async (url: string, init?: RequestInit) => {
      if (url === '/api/conversaciones/' && init?.method === 'POST') {
        summaries = [
          {
            id: 'conv-new',
            name: 'Auditoría Red Team #3',
            creation_date: '10 Dic',
            last_msg: null,
          },
          ...summaries,
        ];
        return {
          ok: true,
          json: async () => ({ id: 'conv-new', mensaje: 'Creada' }),
        };
      }
      if (url === '/api/conversaciones/') {
        return { ok: true, json: async () => ({ conversations: summaries }) };
      }
      if (url === '/api/conversaciones/conv-1?limite=20') {
        return { ok: true, json: async () => ({ conversacion_id: 'conv-1', historial: [] }) };
      }
      if (url === '/api/conversaciones/conv-new?limite=20') {
        return {
          ok: true,
          json: async () => ({
            conversacion_id: 'conv-new',
            historial: [
              {
                id: 'm-init',
                role: 'assistant',
                content: 'Sesión iniciada.',
                timetag: '2026-12-10T08:00:00Z',
              },
            ],
          }),
        };
      }
      if (url === '/api/conversaciones/conv-new' && init?.method === 'POST') {
        return { ok: false, status: 500 };
      }
      throw new Error(`Unexpected call: ${url}`);
    });
    vi.stubGlobal('fetch', fetchMock);

    render(<CyberguardChatPage onNavigate={vi.fn()} isDark={true} onToggleTheme={vi.fn()} />);
    await screen.findByRole('heading', { level: 1, name: 'Auditoría Perimetral Q4' });

    fireEvent.click(screen.getByRole('button', { name: 'Nueva conversación' }));

    expect(
      await screen.findByRole('heading', { level: 1, name: 'Auditoría Red Team #3' })
    ).toBeInTheDocument();
    expect(await screen.findByText('Sesión iniciada.')).toBeInTheDocument();

    const textarea = screen.getByPlaceholderText(/Escribe instrucciones para los agentes/i);
    fireEvent.change(textarea, { target: { value: 'Mensaje que fallará' } });
    fireEvent.click(screen.getByRole('button', { name: 'Enviar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'No se pudo enviar el mensaje. Inténtalo de nuevo.'
    );
    expect(screen.queryByText('Mensaje que fallará', { selector: 'p' })).not.toBeInTheDocument();
  });
});
