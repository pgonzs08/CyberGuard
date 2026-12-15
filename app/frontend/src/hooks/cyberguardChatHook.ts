import { useCallback, useEffect, useMemo, useState } from 'react';
import {
  createConversation,
  getConversation,
  getConversations,
  sendMessage as sendConversationMessage,
} from '../services/conversationsService';
import type { Conversation, ConversationSummary, Message } from '../model/datamodel';

const formatNow = () =>
  new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

interface UseCyberguardChatHookProps {
  onConversationsUpdated?: (list: ConversationSummary[]) => void;
  onConversationCached?: (conv: Conversation) => void;
}

export function useCyberguardChatHook({
  onConversationsUpdated,
  onConversationCached,
}: UseCyberguardChatHookProps = {}) {
  const [drawerOpen, setDrawerOpen] = useState(true);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [activeId, setActiveId] = useState<string>('');
  const [activeConversation, setActiveConversation] = useState<Conversation | null>(null);

  const [composerText, setComposerText] = useState('');
  const [showPreview, setShowPreview] = useState(false);

  const [isLoadingList, setIsLoadingList] = useState<boolean>(true);
  const [isLoadingConversation, setIsLoadingConversation] = useState<boolean>(false);
  const [isSending, setIsSending] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const refreshConversations = useCallback(async () => {
    try {
      const list = await getConversations();
      setConversations(list);
      onConversationsUpdated?.(list);
      setActiveId((current) => {
        if (current && list.some((c) => c.id === current)) return current;
        return list[0]?.id ?? '';
      });
      setErrorMsg(null);
    } catch (err) {
      console.error('Error al recuperar conversaciones:', err);
      setErrorMsg('No se pudieron cargar las conversaciones desde el backend.');
    }
  }, [onConversationsUpdated]);

  // Carga inicial de la lista de conversaciones desde el backend
  useEffect(() => {
    setIsLoadingList(true);
    refreshConversations().finally(() => setIsLoadingList(false));
  }, [refreshConversations]);

  // Carga del historial cada vez que cambia la conversación activa
  useEffect(() => {
    if (!activeId) {
      setActiveConversation(null);
      return;
    }

    let cancelled = false;
    setActiveConversation(null);
    setIsLoadingConversation(true);

    getConversation(activeId)
      .then((conv) => {
        if (cancelled) return;
        setActiveConversation(conv);
        setErrorMsg(null);
      })
      .catch((err) => {
        if (cancelled) return;
        console.error('Error al recuperar la conversación:', err);
        setErrorMsg('No se pudo cargar la conversación.');
      })
      .finally(() => {
        if (!cancelled) setIsLoadingConversation(false);
      });

    return () => {
      cancelled = true;
    };
  }, [activeId]);

  // getConversation solo devuelve el historial; name/creation_date se toman de ConversationSummary
  const activeConversationView = useMemo<Conversation | null>(() => {
    if (!activeConversation) return null;
    const summary = conversations.find((c) => c.id === activeConversation.id);
    const merged = summary
      ? { ...activeConversation, name: summary.name, creation_date: summary.creation_date }
      : activeConversation;
    return merged;
  }, [activeConversation, conversations]);

  useEffect(() => {
    if (activeConversationView) {
      onConversationCached?.(activeConversationView);
    }
  }, [activeConversationView, onConversationCached]);

  const selectConversation = (id: string) => {
    setActiveId(id);
    setErrorMsg(null);
  };

  const createNewConversation = async () => {
    setErrorMsg(null);
    try {
      const res = await createConversation();
      await refreshConversations();
      setActiveId(res.conversacion_id);
    } catch (err) {
      console.error('Error al crear la conversación:', err);
      setErrorMsg('No se pudo crear la conversación en el backend.');
    }
  };

  const sendMessage = async (customText?: string) => {
    const content = (customText ?? composerText).trim();
    if (!content || !activeId || !activeConversation || isSending) return;

    const conversationId = activeId;
    const userMessage: Message = {
      id: `tmp_${Date.now()}`,
      role: 'user',
      timetag: formatNow(),
      content,
    };

    const updateIfSame = (fn: (msgs: Message[]) => Message[]) =>
      setActiveConversation((prev) =>
        prev && prev.id === conversationId ? { ...prev, content: fn(prev.content) } : prev
      );

    // 1. Actualización optimista
    updateIfSame((msgs) => [...msgs, userMessage]);
    if (!customText) {
      setComposerText('');
      setShowPreview(false);
    }
    setIsSending(true);
    setErrorMsg(null);

    try {
      // 2. Llamada al backend
      const botResponse = await sendConversationMessage(content, conversationId);

      // 3. Añadir la respuesta del agente
      updateIfSame((msgs) => [...msgs, botResponse]);

      // 4. Actualizar resumen lateral (last_msg)
      void refreshConversations();
    } catch (err) {
      console.error('Error al comunicarse con el backend:', err);
      // Revertir mensaje optimista si falla
      updateIfSame((msgs) => msgs.filter((m) => m.id !== userMessage.id));
      if (!customText) {
        setComposerText(content);
      }
      setErrorMsg('No se pudo enviar el mensaje. Inténtalo de nuevo.');
    } finally {
      setIsSending(false);
    }
  };

  return {
    drawerOpen,
    setDrawerOpen,
    conversations,
    activeId,
    activeConversation: activeConversationView,
    composerText,
    setComposerText,
    showPreview,
    setShowPreview,
    isLoadingList,
    isLoadingConversation,
    isSending,
    errorMsg,
    setErrorMsg,
    refreshConversations,
    selectConversation,
    createNewConversation,
    sendMessage,
  };
}
