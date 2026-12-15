import { createFileRoute, Link, useNavigate } from "@tanstack/react-router";
import { useState, useEffect, useRef } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  FileText,
  Loader2,
  Upload,
  MessageCircleQuestion,
  Sparkles,
  RotateCcw,
  TrendingUp,
} from "lucide-react";
import { AppShell } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";
import {
  getToken,
  getDocuments,
  uploadDocument,
  retryDocument,
  safeDocumentError,
  getAllMastery,
  getWeakTopics,
  trySampleNotes,
  wakeServer,
} from "@/lib/api";
import { countDocuments } from "@/lib/document-stats.js";

export const Route = createFileRoute("/")({
  head: () => ({
    meta: [
      { title: "PrepMate — Upload your notes and study smarter" },
      {
        name: "description",
        content:
          "Upload PDF notes to PrepMate and turn them into summaries, quizzes and revision plans built around your weak topics.",
      },
      { property: "og:title", content: "PrepMate — Upload your notes and study smarter" },
      {
        property: "og:description",
        content: "Turn your lecture PDFs into summaries, quizzes and targeted revision.",
      },
    ],
  }),
  component: HomePage,
});

function HomePage() {
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [serverSlow, setServerSlow] = useState(false);
  const [retryingId, setRetryingId] = useState<number | null>(null);
  const [retryError, setRetryError] = useState<string | null>(null);
  const [retryErrorId, setRetryErrorId] = useState<number | null>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  // Client-only state -- server render ke waqt yeh hamesha false rehta hai,
  // taaki localStorage ko render ke dauraan kabhi touch na karein.
  const [hasToken, setHasToken] = useState(false);

  useEffect(() => {
    let active = true;
    const timer = window.setTimeout(() => active && setServerSlow(true), 5000);
    wakeServer()
      .catch((error: unknown) => {
        if (error instanceof Error && error.message.includes("VITE_API_BASE_URL")) {
          setUploadError(error.message);
        }
      })
      .finally(() => window.clearTimeout(timer));
    const token = getToken();
    if (!token) {
      navigate({ to: "/login" });
    } else {
      setHasToken(true);
    }
    return () => {
      active = false;
      window.clearTimeout(timer);
    };
  }, [navigate]);

  const { data: documents = [], isLoading } = useQuery({
    queryKey: ["documents"],
    queryFn: getDocuments,
    enabled: hasToken,
    refetchInterval: (query) =>
      query.state.data?.some(
        (document) => document.status === "pending" || document.status === "processing",
      )
        ? 1500
        : false,
  });
  const { data: mastery = [] } = useQuery({
    queryKey: ["mastery", "all"],
    queryFn: getAllMastery,
    enabled: hasToken,
  });
  const { data: weakTopics = [] } = useQuery({
    queryKey: ["mastery", "weak", 0.6, 2],
    queryFn: () => getWeakTopics(0.6, 2),
    enabled: hasToken,
  });
  const stats = countDocuments(documents);
  const averageMastery = mastery.length
    ? Math.round(
        (mastery.reduce((total, item) => total + item.mastery_score, 0) / mastery.length) * 100,
      )
    : 0;
  const focusTopics = [...mastery].sort((a, b) => a.mastery_score - b.mastery_score).slice(0, 3);

  const handleFiles = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const file = files[0];
    if (!file) return;

    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setUploadError("Only PDF files are supported.");
      return;
    }

    setUploadError(null);
    setUploading(true);
    try {
      await uploadDocument(file);
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Upload failed. Please try again.");
    } finally {
      setUploading(false);
    }
  };

  const handleRetry = async (documentId: number) => {
    setRetryingId(documentId);
    setRetryError(null);
    setRetryErrorId(null);
    try {
      await retryDocument(documentId);
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
    } catch (err) {
      setRetryError(err instanceof Error ? err.message : "Retry failed. Please try again.");
      setRetryErrorId(documentId);
    } finally {
      setRetryingId(null);
    }
  };

  const handleSample = async () => {
    setUploadError(null);
    setUploading(true);
    try {
      await trySampleNotes();
      await queryClient.invalidateQueries({ queryKey: ["documents"] });
    } catch (err) {
      setUploadError(err instanceof Error ? err.message : "Could not load sample notes.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <AppShell
      title="Welcome back 👋"
      subtitle="Upload notes, then let PrepMate do the heavy lifting."
      action={
        <Button asChild className="hidden rounded-xl font-semibold sm:inline-flex">
          <Link to="/quiz">Start a quiz</Link>
        </Button>
      }
    >
      <div className="mx-auto grid max-w-6xl gap-5">
        <section
          onDragOver={(e) => {
            e.preventDefault();
            setDragging(true);
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(e) => {
            e.preventDefault();
            setDragging(false);
            handleFiles(e.dataTransfer.files);
          }}
          className={cn(
            "home-upload rounded-3xl border-2 border-dashed border-border bg-card p-10 text-center shadow-soft transition-colors",
            dragging && "border-primary bg-accent",
          )}
        >
          <span className="mx-auto grid size-14 place-items-center rounded-2xl bg-accent text-accent-foreground">
            <Upload className="size-6" />
          </span>
          <h2 className="mt-4 text-lg font-bold">Drop your PDF notes here</h2>
          <p className="mx-auto mt-1 max-w-sm text-sm text-muted-foreground">
            Lecture slides, handwritten scans or textbook chapters — up to 5 MB and 40 pages each.
          </p>

          <input
            ref={fileInputRef}
            type="file"
            accept="application/pdf"
            className="hidden"
            onChange={(e) => handleFiles(e.target.files)}
          />
          <Button
            className="mt-5 rounded-xl font-semibold"
            disabled={uploading}
            onClick={() => fileInputRef.current?.click()}
          >
            {uploading ? (
              <>
                <Loader2 className="mr-2 size-4 animate-spin" /> Uploading…
              </>
            ) : (
              "Browse files"
            )}
          </Button>
          <Button
            variant="secondary"
            className="ml-2 mt-5 rounded-xl"
            disabled={uploading}
            onClick={handleSample}
          >
            Try with sample notes
          </Button>
          {serverSlow && (
            <p className="mt-2 text-xs text-muted-foreground">Server may take ~30s to wake up</p>
          )}

          {uploadError && (
            <p className="mt-3 text-sm font-medium text-destructive">{uploadError}</p>
          )}
        </section>

        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {[
            {
              label: "Materials",
              value: String(stats.materials),
              icon: FileText,
              detail: "PDF notes uploaded",
            },
            {
              label: "Processed",
              value: String(stats.processed),
              icon: RotateCcw,
              detail: "Ready to study",
            },
            {
              label: "Weak topics",
              value: String(weakTopics.length),
              icon: AlertTriangle,
              detail: "Could use another review",
            },
            {
              label: "Avg. mastery",
              value: `${averageMastery}%`,
              icon: TrendingUp,
              detail: "Across tracked topics",
            },
          ].map((stat) => (
            <div key={stat.label} className="home-stat-card rounded-2xl bg-card p-4 shadow-soft">
              <stat.icon className="size-5 text-primary" />
              <p className="mt-2 text-2xl font-extrabold">{stat.value}</p>
              <p className="text-sm font-semibold">{stat.label}</p>
              <p className="mt-0.5 text-xs text-muted-foreground">{stat.detail}</p>
            </div>
          ))}
        </div>

        <section className="home-focus-section">
          <div className="mb-3 flex items-center justify-between gap-3">
            <h2 className="text-base font-bold">Continue studying / weak topics</h2>
            <Link
              to="/progress"
              search={{ run_id: undefined }}
              className="text-xs font-semibold text-primary hover:underline"
            >
              View progress
            </Link>
          </div>
          {focusTopics.length ? (
            <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {focusTopics.map((item) => {
                const accuracy = Math.round(item.mastery_score * 100);
                return (
                  <article
                    key={item.topic}
                    className="home-focus-card rounded-2xl bg-card p-4 shadow-soft"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h3 className="truncate text-sm font-bold">{item.topic}</h3>
                        <p className="mt-1 text-xs text-muted-foreground">
                          {item.total_attempts} quiz attempts
                        </p>
                      </div>
                      <span className="text-sm font-bold text-primary">{accuracy}%</span>
                    </div>
                    <div className="home-mastery-track mt-3">
                      <span style={{ width: `${accuracy}%` }} />
                    </div>
                    <Button asChild size="sm" variant="secondary" className="mt-3 rounded-lg">
                      <Link to="/quiz" search={{ topic: item.topic }}>
                        Practice topic
                      </Link>
                    </Button>
                  </article>
                );
              })}
            </div>
          ) : (
            <p className="rounded-2xl bg-card p-4 text-sm text-muted-foreground shadow-soft">
              Take a quiz to build your topic mastery and get a personalized study focus.
            </p>
          )}
        </section>

        <section className="home-materials-section">
          <h2 className="mb-3 text-base font-bold">Your materials</h2>

          {isLoading && <p className="text-sm text-muted-foreground">Loading your materials…</p>}

          {!isLoading && documents.length === 0 && (
            <p className="text-sm text-muted-foreground">
              No materials yet — drop a PDF above to get started.
            </p>
          )}

          <div className="home-material-list rounded-2xl bg-card px-4 shadow-soft">
            {documents.map((m) => (
              <article key={m.id} className="home-material-row">
                <div className="flex items-start gap-3">
                  <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-secondary text-secondary-foreground">
                    <FileText className="size-5" />
                  </span>
                  <div className="min-w-0 flex-1">
                    <h3 className="truncate font-bold">{m.filename}</h3>
                    <p className="mt-0.5 text-xs text-muted-foreground">
                      {new Date(m.uploaded_at).toLocaleDateString()}
                    </p>
                  </div>
                </div>
                <div className="mt-4 flex items-center justify-between gap-2">
                  {m.status === "processed" ? (
                    <Badge className="rounded-lg bg-success text-success-foreground">Ready</Badge>
                  ) : m.status === "failed" ? (
                    <Badge className="rounded-lg bg-destructive text-destructive-foreground">
                      Failed
                    </Badge>
                  ) : (
                    <Badge className="rounded-lg bg-warning text-warning-foreground">
                      <Loader2 className="mr-1 size-3 animate-spin" />{" "}
                      {m.status === "pending" ? "Pending" : "Processing"}
                    </Badge>
                  )}
                  <div className="flex gap-1">
                    {m.status === "processed" ? (
                      <>
                        <Button
                          asChild
                          variant="ghost"
                          size="sm"
                          className="rounded-lg font-semibold"
                        >
                          <Link to="/ask">
                            <MessageCircleQuestion className="size-4" /> Ask
                          </Link>
                        </Button>
                        <Button
                          asChild
                          variant="ghost"
                          size="sm"
                          className="rounded-lg font-semibold"
                        >
                          <Link to="/topics">
                            <Sparkles className="size-4" /> Topics
                          </Link>
                        </Button>
                        <Button
                          asChild
                          variant="ghost"
                          size="sm"
                          className="rounded-lg font-semibold"
                        >
                          <Link to="/quiz">
                            <Sparkles className="size-4" /> Quiz
                          </Link>
                        </Button>
                      </>
                    ) : m.status === "failed" ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        className="rounded-lg"
                        disabled={retryingId === m.id}
                        onClick={() => handleRetry(m.id)}
                      >
                        {retryingId === m.id ? (
                          <Loader2 className="mr-1 size-3 animate-spin" />
                        ) : (
                          <RotateCcw className="mr-1 size-3" />
                        )}
                        Retry
                      </Button>
                    ) : null}
                  </div>
                </div>
                {m.status === "failed" && safeDocumentError(m.error_message) && (
                  <p className="mt-2 text-sm text-destructive">
                    {safeDocumentError(m.error_message)}
                  </p>
                )}
                {retryError && retryingId === null && retryErrorId === m.id && (
                  <p className="mt-2 text-sm text-destructive">{retryError}</p>
                )}
              </article>
            ))}
          </div>
        </section>
      </div>
    </AppShell>
  );
}
