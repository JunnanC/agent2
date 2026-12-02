import { useNavigate, useParams } from "react-router-dom";
import { useQueryClient } from "@tanstack/react-query";
import { LabDesignDialog } from "@/components/lab-design";
export function ExperimentDesign() {
  const { courseId = "", publicationId = "" } = useParams();
  const navigate = useNavigate(); const client = useQueryClient();
  const back = () => navigate(`/courses/${courseId}/publishing`);
  return <LabDesignDialog courseId={courseId} publicationId={publicationId} onClose={back} onSaved={() => { void client.invalidateQueries(); back(); }} />;
}
