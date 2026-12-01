import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { managedAi, type AiProfile, type AiProvider, type AiSetup } from "../lib/api";
import { aiCopy, aiError, type AiCopy } from "../lib/aiCopy";
import { qk } from "../lib/queryKeys";
import { useLang } from "../lib/i18n";
import { Button } from "./ui/Button";
import { Input, Textarea } from "./ui/Input";
import { Select } from "./ui/Select";
import { LoadingState, ErrorState } from "./ui/StateViews";

function ConnectionForm({ setup, copy }: { setup: AiSetup; copy: AiCopy }) {
  const client = useQueryClient();
  const [provider, setProvider] = useState<AiProvider>(setup.provider);
  const [model, setModel] = useState(setup.model);
  const [key, setKey] = useState("");
  const mutation = useMutation({
    mutationFn: () => managedAi.connect({ provider, model: model.trim(), api_key: key.trim() || undefined }),
    onSuccess: (saved) => {
      setKey("");
      client.setQueryData(qk.aiSetup(), saved);
    },
  });
  const savedProvider = setup.connected && provider === setup.provider;
  return (
    <form className="space-y-3" onSubmit={(event) => { event.preventDefault(); mutation.mutate(); }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Select id="model-provider" label={copy.provider} value={provider} onChange={(event) => {
          const next = event.target.value as AiProvider;
          setProvider(next);
          setKey("");
          setModel(next === setup.provider ? setup.model : next === "codex" ? "default" : "gpt-4.1-mini");
          mutation.reset();
        }}>
          <option value="openai">OpenAI API</option>
          {(setup.local_codex || setup.provider === "codex") && <option value="codex">Codex · ChatGPT</option>}
        </Select>
        <Input id="connection-model" label={copy.model} required maxLength={120} value={model}
          onChange={(event) => setModel(event.target.value)} />
      </div>
      <Input id="connection-secret" label={provider === "codex" ? copy.pairing : copy.apiKey}
        value={key} type="password" autoComplete="off" required={!savedProvider} maxLength={512}
        placeholder={savedProvider ? "••••••••" : undefined} onChange={(event) => setKey(event.target.value)} />
      <Button type="submit" size="sm" loading={mutation.isPending} disabled={!model.trim()}>{copy.connect}</Button>
      {mutation.isError && <p role="alert" className="text-sm text-red-700">{aiError(copy, mutation.error)}</p>}
      {mutation.isSuccess && <p role="status" className="text-sm text-green-700">{copy.connected}</p>}
    </form>
  );
}

function ProfileForm({ profile, copy, onClose }: { profile?: AiProfile; copy: AiCopy; onClose: () => void }) {
  const client = useQueryClient();
  const [name, setName] = useState(profile?.name ?? "");
  const [model, setModel] = useState(profile?.model ?? "");
  const [instructions, setInstructions] = useState(profile?.instructions ?? "");
  const mutation = useMutation({
    mutationFn: () => managedAi.saveProfile({ name: name.trim(), model: model.trim() || null, instructions: instructions.trim() }, profile?.id),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: qk.aiSetup() });
      client.invalidateQueries({ queryKey: qk.members() });
      onClose();
    },
  });
  return (
    <form className="space-y-3 rounded-xl border border-brand-100 bg-brand-50/50 p-4"
      onSubmit={(event) => { event.preventDefault(); mutation.mutate(); }}>
      <div className="grid gap-3 sm:grid-cols-2">
        <Input label={copy.name} required maxLength={200} value={name} onChange={(event) => setName(event.target.value)} />
        <Input label={copy.modelOverride} maxLength={120} placeholder={copy.defaultModel} value={model} onChange={(event) => setModel(event.target.value)} />
      </div>
      <Textarea label={copy.instructions} required rows={3} maxLength={8000} value={instructions}
        onChange={(event) => setInstructions(event.target.value)} />
      {mutation.isError && <p role="alert" className="text-sm text-red-700">{aiError(copy, mutation.error)}</p>}
      <div className="flex flex-wrap gap-2">
        <Button type="submit" size="sm" loading={mutation.isPending} disabled={!name.trim() || !instructions.trim()}>{copy.save}</Button>
        <Button type="button" size="sm" variant="secondary" onClick={onClose}>{copy.cancel}</Button>
      </div>
    </form>
  );
}

export function ManagedAgents() {
  const { lang } = useLang();
  const copy = aiCopy[lang];
  const query = useQuery({ queryKey: qk.aiSetup(), queryFn: managedAi.setup });
  const [editing, setEditing] = useState<string | null>(null);
  if (query.isLoading) return <LoadingState />;
  if (query.isError || !query.data) return <ErrorState message={copy.genericError} onRetry={() => query.refetch()} />;
  const setup = query.data;
  return (
    <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.15fr)]">
      <section className="qf-panel qf-model-panel space-y-4" aria-labelledby="model-heading">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="model-heading" className="font-semibold text-gray-900">{copy.ai}</h2>
          <span className={setup.connected ? "qf-workflow-state text-xs font-medium" : "text-xs text-gray-600"}>
            {setup.connected ? copy.connected : copy.disconnected}
          </span>
        </div>
        {setup.available ? <ConnectionForm setup={setup} copy={copy} /> : <p className="text-sm text-gray-600">{copy.unavailable}</p>}
      </section>
      <section className="qf-panel space-y-3" aria-labelledby="profiles-heading">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="profiles-heading" className="font-semibold text-gray-900">{copy.profiles}</h2>
          <Button type="button" variant="secondary" size="sm" disabled={!setup.connected} onClick={() => setEditing("new")}>{copy.create}</Button>
        </div>
        {setup.profiles.length === 0 && <p className="text-sm text-gray-600">{copy.empty}</p>}
        {setup.profiles.map((profile) => (
          <div className="qf-profile-row flex items-center justify-between gap-3" key={profile.id}>
            <div className="flex min-w-0 items-center gap-3">
              <span className="grid h-8 w-8 shrink-0 place-items-center rounded-full bg-white text-xs font-semibold text-gray-700" aria-hidden="true">{profile.name.slice(0, 1)}</span>
              <div className="min-w-0 break-words">
              <p className="text-sm font-medium text-gray-900">{profile.name}</p>
              <p className="text-xs text-gray-600">{(profile.model ?? setup.model) === "default" ? copy.defaultModel : (profile.model ?? setup.model)}</p>
              </div>
            </div>
            <Button type="button" size="sm" variant="ghost" onClick={() => setEditing(profile.id)}>{copy.edit}</Button>
          </div>
        ))}
        {setup.connected && editing && <ProfileForm key={editing} profile={setup.profiles.find((profile) => profile.id === editing)}
          copy={copy} onClose={() => setEditing(null)} />}
      </section>
    </div>
  );
}
