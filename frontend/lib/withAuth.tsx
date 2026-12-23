"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { getMe } from "@/lib/api";
import { saveAuth, getRole } from "@/lib/auth";

export function withAuth(Component: React.ComponentType, allowedRoles: string[]) {
  return function ProtectedPage(props: any) {
    const router = useRouter();
    const [authorized, setAuthorized] = useState(false);

    useEffect(() => {
      // The session is an httpOnly cookie that the page cannot see, so ask the server who we are.
      // (A 401 here is handled by the api client: it clears the hints and sends us to /login.)
      let cancelled = false;
      getMe()
        .then((res) => {
          if (cancelled) return;
          const { role, email, org_id, lab_id } = res.data;
          saveAuth(role, email, org_id, lab_id); // refresh the display hints from the server's answer

          if (!allowedRoles.includes(role)) {
            router.push(role === "teacher" ? "/teacher" : "/admin");
            return;
          }
          setAuthorized(true);
        })
        .catch(() => {
          if (!cancelled && !getRole()) router.push("/login");
        });
      return () => {
        cancelled = true;
      };
    }, []);

    if (!authorized) return null;

    return <Component {...props} />;
  };
}
