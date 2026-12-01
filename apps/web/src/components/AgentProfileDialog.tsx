import { useId, useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { aiCopy, aiError } from "../lib/aiCopy";
import { managedAi, type AiProfile, type AiSetup } from "../lib/api";
import { useLang } from "../lib/i18n";
import { qk } from "../lib/queryKeys";
import { Button } from "./ui/Button";
import { Input, Textarea } from "./ui/Input";
import { Modal } from "./ui/Modal";

interface Props {
  profile?: AiProfile;
  onClose: () => void;
  onSaved?: (profile: AiProfile) => void;
}

export function AgentProfileDialog({ profile, onClose, onSaved }: Props) {
  const { lang } = useLang();
  const copy = aiCopy[lang];
  const formId = useId();
  const client = useQueryClient();
  const [name, setName] = useState(profile?.name ?? "");
  const [model, setModel] = useState(profile?.model ?? "");
  const [instructions, setInstructions] = useState(profile?.instructions ?? "");
  const mutation = useMutation({
    mutationFn: () => managedAi.saveProfile({
      name: name.trim(), model: model.trim() || null, instructions: instructions.trim(),
    }, profile?.id),
    onSuccess: (saved) => {
      client.setQueryData<AiSetup>(qk.aiSetup(), (current) => current && ({
        ...current,
        profiles: profile
          ? current.profiles.map((item) => item.id === saved.id ? saved : item)
          : [...current.profiles, saved],
      }));
      client.invalidateQueries({ queryKey: qk.aiSetup() });
      client.invalidateQueries({ queryKey: qk.members() });
      onSaved?.(saved);
      onClose();
    },
  });
  const cancel = () => {
    if (!mutation.isPending) onClose();
  };

  return (
    <Modal open onClose={cancel} title={profile ? copy.editProfile : copy.newProfile} description={copy.profileHint}
      footer={<>
        <Button type="button" variant="secondary" disabled={mutation.isPending} onClick={cancel}>{copy.cancel}</Button>
        <Button type="submit" form={formId} loading={mutation.isPending} disabled={!name.trim() || !instructions.trim()}>
          {copy.save}
        </Button>
      </>}>
      <form id={formId} className="space-y-4"
        onSubmit={(event) => { event.preventDefault(); mutation.mutate(); }}>
        <Input label={copy.name} required maxLength={200} value={name} placeholder={copy.nameExample}
          data-modal-autofocus onChange={(event) => setName(event.target.value)} />
        <Textarea label={copy.instructions} required rows={5} maxLength={8000} value={instructions}
          onChange={(event) => setInstructions(event.target.value)} />
        <Input label={copy.modelOverride} maxLength={120} placeholder={copy.defaultModel} value={model}
          onChange={(event) => setModel(event.target.value)} />
        {mutation.isError && <p role="alert" className="text-sm text-red-700">{aiError(copy, mutation.error)}</p>}
      </form>
    </Modal>
  );
}
