import type { EmployeeFile } from "@/services/hr/hris";

/** What a tab of the employee file needs to know. The server still decides every request. */
export interface TabContext {
  id: number;
  file: EmployeeFile;
  /** employee:write, on someone else's record, and the person still works here. */
  canEdit: boolean;
  /** employee:terminate (HR administrator), on someone else's record, and the person still works here. */
  canTerminate: boolean;
  /** document:manage. HR may add documents to a file even after the person has left. */
  canManageDocuments: boolean;
  /** Can read every employee's file (HR). Decides whether document visibility is shown. */
  isHr: boolean;
}
