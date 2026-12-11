import type { LabEnvironmentInput } from "@edu/api-client";

export type LabEnvironmentField = "name" | "runtime_adapter_id" | "image_id" | "cpu_millicores" | "memory_mb";
export type LabEnvironmentFieldErrors = Partial<Record<LabEnvironmentField, string>>;

export function validateLabEnvironment(input: LabEnvironmentInput): LabEnvironmentFieldErrors {
  const errors: LabEnvironmentFieldErrors = {};
  if (!input.name.trim()) errors.name = "环境名称不能为空。";
  if (!input.runtime_adapter_id) errors.runtime_adapter_id = "请选择已启用运行时。";
  if (!input.image_id) errors.image_id = "请选择已审批镜像。";
  if (!Number.isInteger(input.cpu_millicores) || input.cpu_millicores < 100 || input.cpu_millicores > 8000) {
    errors.cpu_millicores = "CPU 必须是 100–8000 之间的整数（毫核）。";
  }
  if (!Number.isInteger(input.memory_mb) || input.memory_mb < 64 || input.memory_mb > 16384) {
    errors.memory_mb = "内存必须是 64–16384 之间的整数（MiB）。";
  }
  return errors;
}
