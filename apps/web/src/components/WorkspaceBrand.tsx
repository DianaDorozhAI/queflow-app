export function WorkspaceBrand({ light = false }: { light?: boolean }) {
  const mark = light ? "landing/queflow-mark-footer.svg" : "queflow-mark.png";
  return (
    <span className="qf-wordmark">
      <img src={`${import.meta.env.BASE_URL}${mark}`} width="27" height="27" alt="" />
      QueviFlow
    </span>
  );
}
