export function WorkspaceBrand({ light = false }: { light?: boolean }) {
  const mark = `${import.meta.env.BASE_URL}landing/queflow-mark-footer.svg`;
  return (
    <span className={light ? "qf-wordmark qf-wordmark--on-dark" : "qf-wordmark"}>
      <span className="qf-wordmark-mark" aria-hidden="true" style={{ maskImage: `url("${mark}")` }} />
      <span><span className="qf-wordmark-initial">Q</span>Flow</span>
    </span>
  );
}
