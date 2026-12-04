import React, { createContext, useContext } from "react";

/** The organisation's name and the words it uses for its layers, roles and privacy levels. Loaded from the server
 *  (GET /org/profile) and editable there; the values below are only neutral placeholders until it has loaded. */
export type Profile = Record<string, string>;
/** The application's own name (the organisation's names come from the server). */
export const APP_NAME = "HRAG";

export const PLACEHOLDER: Profile = {
  org_name: "", org_short_name: "HRAG", org_tagline: "", org_emblem: "",
  unit_headquarters: "Headquarters", unit_cluster: "Cluster", unit_laboratory: "Laboratory", unit_department: "Department",
  role_hq: "Administrator", role_director_cluster: "Director", role_director_laboratory: "Director",
  role_director_headquarters: "Director", role_hod: "Head", role_employee: "Staff", role_pi: "Principal Investigator",
  level_public: "Public", level_cluster: "Cluster", level_lab: "Laboratory", level_internal: "Department",
  level_confidential: "Confidential", flag_restricted: "Department restricted", flag_partner_shared: "Share with project partners",
};

const Ctx = createContext<{ profile: Profile; reload: () => void }>({ profile: PLACEHOLDER, reload: () => {} });
export const ProfileProvider = ({ profile, reload, children }: { profile: Profile; reload: () => void; children: React.ReactNode }) =>
  <Ctx.Provider value={{ profile, reload }}>{children}</Ctx.Provider>;
export const useProfile = () => useContext(Ctx).profile;
export const useReloadProfile = () => useContext(Ctx).reload;
