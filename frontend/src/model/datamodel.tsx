export interface Message {
  id: string;
  role: string; // 'user' o 'assistant'
  timetag: string;
  content: string;
}

export interface Conversation {
  id: string;
  name: string;
  owner: string;
  creation_date: string;
  content: Message[];
}

export interface ConversationSummary {
  id: string;
  name: string;
  creation_date: string;
  last_msg: Message | null;
}
