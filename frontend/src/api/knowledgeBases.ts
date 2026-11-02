/**
 * The seeded knowledge bases a question can be answered from (ids from data/seed/kbs.sql, created by
 * migration 0002). IT-Restricted is left out until Session 9 adds access control and GET /api/kbs.
 */
export const KNOWLEDGE_BASES: { id: string; name: string }[] = [
  { id: "efc6d895-0699-5e27-9e7a-29cf18c77cb0", name: "General" },
  { id: "93bc9287-997c-5950-ad3c-a0592573d6a6", name: "Products" },
  { id: "3a7a934b-ded0-5634-b682-cb26fed256bd", name: "Operations" },
];
