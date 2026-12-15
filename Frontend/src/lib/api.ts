/**
 * PrepMate API client.
 * Har backend endpoint yahan se ek typed function hai.
 * Token localStorage mein rehta hai; protected calls automatically
 * Authorization header attach kar dete hain.
 */

export function resolveApiBaseUrl(configured: string | undefined, isDevelopment: boolean): string {
  const value = configured?.trim().replace(/\/+$/, "");
  if (value) return value;
  return isDevelopment ? "http://127.0.0.1:8000" : "";
}

const API_BASE_URL = resolveApiBaseUrl(import.meta.env["VITE_API_BASE_URL"], import.meta.env.DEV);

function requireApiBaseUrl(): string {
  if (!API_BASE_URL) {
    throw new Error("VITE_API_BASE_URL must be configured for this production build.");
  }
  return API_BASE_URL;
}

const TOKEN_KEY = "prepmate_token";
export const API_BASE = API_BASE_URL;

export async function wakeServer(): Promise<void> {
  await fetch(`${requireApiBaseUrl()}/health`, { method: "GET", cache: "no-store" });
}

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string) {
  localStorage.setItem(TOKEN_KEY, token);
}

export function clearToken() {
  localStorage.removeItem(TOKEN_KEY);
}

class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(`HTTP ${status}: ${message}`);
    this.status = status;
  }
}

class NetworkError extends Error {
  constructor() {
    super(`Cannot reach the server at ${API_BASE_URL}`);
    this.name = "NetworkError";
  }
}

function describeApiDetail(detail: unknown): string {
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item) => {
        if (!item || typeof item !== "object") return String(item);
        const issue = item as { loc?: unknown[]; msg?: unknown };
        const location = Array.isArray(issue.loc) ? issue.loc.join(".") : "request";
        return `${location}: ${typeof issue.msg === "string" ? issue.msg : "Invalid value"}`;
      })
      .join("; ");
  }
  if (detail && typeof detail === "object") return JSON.stringify(detail);
  return "The server returned an error without details.";
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  auth: boolean = true,
): Promise<T> {
  const headers: Record<string, string> = {
    ...(options.headers as Record<string, string>),
  };

  if (auth) {
    const token = getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;
  }

  const baseUrl = requireApiBaseUrl();
  let res: Response;
  try {
    res = await fetch(`${baseUrl}${path}`, { ...options, headers });
  } catch {
    throw new NetworkError();
  }

  if (!res.ok) {
    if (auth && res.status === 401) {
      clearToken();
      if (typeof window !== "undefined" && window.location.pathname !== "/login") {
        window.location.replace("/login");
      }
    }
    let detail: unknown = res.statusText;
    try {
      const body = await res.json();
      detail = body?.detail ?? body?.message ?? detail;
    } catch {
      // response JSON nahi tha, statusText hi use karo
    }
    throw new ApiError(describeApiDetail(detail), res.status);
  }

  // 204 No Content jaisi responses ke liye
  if (res.status === 204) return undefined as T;
  return res.json();
}

// ---------- Auth ----------

export type User = { id: number; email: string; created_at: string };
export type Token = { access_token: string; token_type: string };

export function signup(email: string, password: string): Promise<User> {
  return request<User>(
    "/auth/signup",
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ email, password }),
    },
    false,
  );
}

export async function login(email: string, password: string): Promise<Token> {
  // backend OAuth2PasswordRequestForm expect karta hai -> form-encoded body,
  // JSON nahi. "username" field mein email jayega (OAuth2 spec convention).
  const body = new URLSearchParams();
  body.set("username", email);
  body.set("password", password);

  const token = await request<Token>(
    "/auth/login",
    {
      method: "POST",
      headers: { "Content-Type": "application/x-www-form-urlencoded" },
      body,
    },
    false,
  );

  setToken(token.access_token);
  return token;
}

export function logout() {
  clearToken();
}

// ---------- Documents ----------

export type Document = {
  id: number;
  filename: string;
  status: string;
  error_message?: string | null;
  uploaded_at: string;
};

export function uploadDocument(file: File): Promise<Document> {
  const formData = new FormData();
  formData.append("file", file);

  return request<Document>("/documents/upload", {
    method: "POST",
    body: formData,
    // Content-Type jaanbujh ke set nahi kiya -- browser khud
    // multipart boundary ke saath set karega
  });
}

export function trySampleNotes(): Promise<Document> {
  return request<Document>("/documents/sample-notes", { method: "POST" });
}

export function getDocuments(): Promise<Document[]> {
  return request<Document[]>("/documents");
}

export function getDocument(documentId: number): Promise<Document> {
  return request<Document>(`/documents/${documentId}`);
}

export function retryDocument(documentId: number): Promise<Document> {
  return request<Document>(`/documents/${documentId}/retry`, { method: "POST" });
}

export function regenerateTopics(documentId: number): Promise<Document> {
  return request<Document>(`/documents/${documentId}/regenerate-topics`, { method: "POST" });
}

export function safeDocumentError(message?: string | null): string | null {
  if (!message) return null;
  if (/error code:|["']error["']\s*:|gsk_[a-z0-9_-]+|invalid api key/i.test(message)) {
    return "The AI service is not configured correctly. Check GROQ_API_KEY on the server.";
  }
  return message;
}

// ---------- Q&A ----------

export type Citation = { source: string; page: number; snippet: string };
export type AnswerResponse = {
  question: string;
  answer: string;
  citations: Citation[];
  follow_ups: string[];
};
export type ChatMessage = {
  id: number;
  role: "user" | "assistant";
  content: string;
  citations: Citation[];
  follow_ups: string[];
  created_at: string;
};

export function getChatHistory(): Promise<ChatMessage[]> {
  return request<ChatMessage[]>("/qna/history");
}

export function askQuestion(question: string, n_results = 3): Promise<AnswerResponse> {
  return request<AnswerResponse>("/qna/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question, n_results }),
  });
}

// ---------- Quiz ----------

export type QuizQuestion = {
  id: number;
  question_text: string;
  options: string[];
};

export type Quiz = {
  id: number;
  topic: string;
  created_at: string;
  questions: QuizQuestion[];
};

export type QuizHistoryItem = {
  id: number;
  topic: string;
  created_at: string;
  question_count: number;
};

export type QuizRun = { id: number; quiz_id: number; started_at: string };
export type QuizRunResult = {
  id: number;
  quiz_id: number;
  topic: string;
  correct: number;
  total: number;
  accuracy: number;
  duration_seconds: number;
  finished_at: string | null;
};

export function getQuizzes(): Promise<QuizHistoryItem[]> {
  return request<QuizHistoryItem[]>("/quiz");
}

export function getQuiz(quizId: number): Promise<Quiz> {
  return request<Quiz>(`/quiz/${quizId}`);
}

export function startQuizRun(quizId: number): Promise<QuizRun> {
  return request<QuizRun>(`/quiz/${quizId}/runs`, { method: "POST" });
}

export function finishQuizRun(runId: number): Promise<QuizRunResult> {
  return request<QuizRunResult>(`/quiz/runs/${runId}/finish`, { method: "POST" });
}

export function getQuizRun(runId: number): Promise<QuizRunResult> {
  return request<QuizRunResult>(`/quiz/runs/${runId}`);
}

export function generateQuiz(
  topic: string,
  num_questions = 5,
  document_id?: number,
  difficulty: "easy" | "medium" | "hard" = "medium",
): Promise<Quiz> {
  return request<Quiz>("/quiz/generate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ topic, num_questions, document_id, difficulty }),
  });
}

export type AttemptResult = {
  question_id: number;
  is_correct: boolean;
  correct_answer: string;
  explanation: string | null;
};

export function submitAttempt(
  question_id: number,
  selected_option: string,
  run_id: number,
): Promise<AttemptResult> {
  return request<AttemptResult>("/quiz/attempt", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question_id, selected_option, run_id }),
  });
}

// ---------- Mastery ----------

export type TopicMastery = {
  topic: string;
  total_attempts: number;
  correct: number;
  mastery_score: number;
  mastery_state: "not_started" | "learning" | "improving" | "strong" | "mastered";
  raw_accuracy: number;
};

export function getAllMastery(): Promise<TopicMastery[]> {
  return request<TopicMastery[]>("/mastery/all");
}

export function getWeakTopics(threshold = 0.6, min_attempts = 2): Promise<string[]> {
  return request<string[]>(`/mastery/weak?threshold=${threshold}&min_attempts=${min_attempts}`);
}

export type Topic = {
  id: number;
  name: string;
  description: string;
  document_id: number;
  document_filename: string;
  mastery_score: number;
  mastery_state: TopicMastery["mastery_state"];
  raw_accuracy: number;
  total_attempts: number;
  parent_topic_id: number | null;
  learning_objectives: string[];
  difficulty: "easy" | "medium" | "hard" | null;
  confidence_score: number;
  source_document_ids: number[];
  supporting_chunk_ids: string[];
  supporting_pages: number[];
  subtopics: string[];
};

export type TopicRecovery = {
  document_id: number;
  document_filename: string;
  regenerating: boolean;
};
export type TopicsResponse = {
  topic_count: number;
  document_count: number;
  topics: Topic[];
  needs_regeneration: TopicRecovery[];
};

export function getTopics(documentId?: number): Promise<TopicsResponse> {
  return request<TopicsResponse>(`/topics${documentId ? `?document_id=${documentId}` : ""}`);
}

export type RevisionBullet = { text: string; source: string; page: number };
export type RevisionTopic = {
  topic: string;
  accuracy: number;
  total_attempts: number;
  notes: RevisionBullet[];
};

export function getRevision(): Promise<RevisionTopic[]> {
  return request<RevisionTopic[]>("/revision");
}

export type MasteryHistoryPoint = {
  date: string;
  correct: number;
  total: number;
  accuracy: number;
};

export function getMasteryHistory(topic?: string): Promise<MasteryHistoryPoint[]> {
  const query = topic ? `?topic=${encodeURIComponent(topic)}` : "";
  return request<MasteryHistoryPoint[]>(`/mastery/history${query}`);
}

export { ApiError, NetworkError };
