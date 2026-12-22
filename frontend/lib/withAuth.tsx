"use client";
import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

export function withAuth(Component: React.ComponentType, allowedRoles: string[]) {
  return function ProtectedPage(props: any) {
    const router = useRouter();
    const [authorized, setAuthorized] = useState(false);

    useEffect(() => {
      const token = localStorage.getItem("auth_token");
      const role = localStorage.getItem("auth_role");

      if (!token || !role) {
        router.push("/login");
        return;
      }

      if (!allowedRoles.includes(role)) {
        if (role === "teacher") router.push("/teacher");
        else router.push("/admin");
        return;
      }

      setAuthorized(true);
    }, []);

    if (!authorized) return null;

    return <Component {...props} />;
  };
}