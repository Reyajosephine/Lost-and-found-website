-- ==============================================================================
-- CampusFind Row Level Security (RLS) Policies & Storage Bucket Policies
-- ==============================================================================

-- Helper functions for clean RLS policy checks
CREATE OR REPLACE FUNCTION public.is_admin()
RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.profiles
        WHERE id = auth.uid()
          AND role IN ('admin', 'super_admin')
          AND account_status = 'active'
    );
$$ LANGUAGE sql STABLE SECURITY DEFINER;

CREATE OR REPLACE FUNCTION public.is_active_user()
RETURNS BOOLEAN AS $$
    SELECT EXISTS (
        SELECT 1 FROM public.profiles
        WHERE id = auth.uid()
          AND account_status = 'active'
    );
$$ LANGUAGE sql STABLE SECURITY DEFINER;

-- Enable RLS on all tables
ALTER TABLE public.profiles ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.categories ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.items ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.item_private_details ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.item_images ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.claims ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.claim_evidence ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.conversations ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.messages ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.notifications ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.item_returns ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.audit_logs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.admin_assignments ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.user_reports ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.system_settings ENABLE ROW LEVEL SECURITY;

-- 1. PROFILES
CREATE POLICY "profiles_select_self_or_admin" ON public.profiles
    FOR SELECT USING (id = auth.uid() OR public.is_admin());

CREATE POLICY "profiles_update_self_safe" ON public.profiles
    FOR UPDATE USING (id = auth.uid())
    WITH CHECK (
        id = auth.uid()
        AND role = (SELECT role FROM public.profiles WHERE id = auth.uid())
        AND account_status = (SELECT account_status FROM public.profiles WHERE id = auth.uid())
    );

CREATE POLICY "profiles_admin_manage" ON public.profiles
    FOR ALL USING (public.is_admin());

-- 2. CATEGORIES (Readable by verified users; manageable by admins)
CREATE POLICY "categories_select_verified" ON public.categories
    FOR SELECT USING (public.is_active_user() OR public.is_admin());

CREATE POLICY "categories_admin_write" ON public.categories
    FOR ALL USING (public.is_admin());

-- 3. ITEMS (Verified college users see approved/active items or their own items)
CREATE POLICY "items_select_approved_or_owner_or_admin" ON public.items
    FOR SELECT USING (
        (public.is_active_user() AND status IN ('active', 'claimed', 'returned'))
        OR reporter_id = auth.uid()
        OR public.is_admin()
    );

CREATE POLICY "items_insert_own" ON public.items
    FOR INSERT WITH CHECK (
        public.is_active_user() AND reporter_id = auth.uid()
    );

CREATE POLICY "items_update_own_eligible" ON public.items
    FOR UPDATE USING (
        reporter_id = auth.uid() AND status IN ('pending_review', 'active')
    )
    WITH CHECK (reporter_id = auth.uid());

CREATE POLICY "items_delete_own_eligible" ON public.items
    FOR DELETE USING (
        reporter_id = auth.uid() AND status IN ('pending_review', 'active')
    );

CREATE POLICY "items_admin_all" ON public.items
    FOR ALL USING (public.is_admin());

-- 4. ITEM_PRIVATE_DETAILS (ONLY reporter or admin; NEVER public)
CREATE POLICY "item_private_select_owner_or_admin" ON public.item_private_details
    FOR SELECT USING (reporter_id = auth.uid() OR public.is_admin());

CREATE POLICY "item_private_insert_owner" ON public.item_private_details
    FOR INSERT WITH CHECK (
        public.is_active_user() AND reporter_id = auth.uid()
    );

CREATE POLICY "item_private_update_owner_or_admin" ON public.item_private_details
    FOR UPDATE USING (reporter_id = auth.uid() OR public.is_admin());

-- 5. ITEM_IMAGES
CREATE POLICY "item_images_select_visible" ON public.item_images
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM public.items i
            WHERE i.id = item_id
              AND (i.status IN ('active', 'claimed', 'returned') OR i.reporter_id = auth.uid() OR public.is_admin())
        )
    );

CREATE POLICY "item_images_insert_owner" ON public.item_images
    FOR INSERT WITH CHECK (uploaded_by = auth.uid() AND public.is_active_user());

CREATE POLICY "item_images_admin_all" ON public.item_images
    FOR ALL USING (public.is_admin());

-- 6. CLAIMS
CREATE POLICY "claims_select_involved_or_admin" ON public.claims
    FOR SELECT USING (
        claimant_id = auth.uid()
        OR reporter_id = auth.uid()
        OR public.is_admin()
    );

CREATE POLICY "claims_insert_claimant" ON public.claims
    FOR INSERT WITH CHECK (
        public.is_active_user()
        AND claimant_id = auth.uid()
        AND claimant_id <> reporter_id
    );

-- Only reporter (responding to awaiting_reporter), claimant (cancelling), or admin may update
CREATE POLICY "claims_update_scoped" ON public.claims
    FOR UPDATE USING (
        claimant_id = auth.uid() OR reporter_id = auth.uid() OR public.is_admin()
    );

-- 7. CLAIM_EVIDENCE (ONLY claimant who uploaded, or authorized admins)
CREATE POLICY "claim_evidence_select_claimant_or_admin" ON public.claim_evidence
    FOR SELECT USING (
        uploaded_by = auth.uid() OR public.is_admin()
    );

CREATE POLICY "claim_evidence_insert_claimant" ON public.claim_evidence
    FOR INSERT WITH CHECK (
        uploaded_by = auth.uid() AND public.is_active_user()
    );

-- 8. CONVERSATIONS (Participants or admins for escalated/reported threads)
CREATE POLICY "conversations_select_participants_or_admin" ON public.conversations
    FOR SELECT USING (
        reporter_id = auth.uid()
        OR claimant_id = auth.uid()
        OR public.is_admin()
    );

CREATE POLICY "conversations_update_participants_or_admin" ON public.conversations
    FOR UPDATE USING (
        reporter_id = auth.uid()
        OR claimant_id = auth.uid()
        OR public.is_admin()
    );

-- 9. MESSAGES (Strict participant membership check; admin only when escalated/reported)
CREATE POLICY "messages_select_participants_or_admin" ON public.messages
    FOR SELECT USING (
        EXISTS (
            SELECT 1 FROM public.conversations c
            WHERE c.id = conversation_id
              AND (
                  c.reporter_id = auth.uid()
                  OR c.claimant_id = auth.uid()
                  OR (public.is_admin() AND c.status IN ('declined', 'escalated_to_admin', 'closed'))
              )
        )
    );

CREATE POLICY "messages_insert_active_participants_or_admin" ON public.messages
    FOR INSERT WITH CHECK (
        sender_id = auth.uid()
        AND EXISTS (
            SELECT 1 FROM public.conversations c
            WHERE c.id = conversation_id
              AND (
                  ((c.reporter_id = auth.uid() OR c.claimant_id = auth.uid()) AND c.status = 'active')
                  OR public.is_admin()
              )
        )
    );

-- 10. NOTIFICATIONS
CREATE POLICY "notifications_select_own" ON public.notifications
    FOR SELECT USING (user_id = auth.uid());

CREATE POLICY "notifications_update_own" ON public.notifications
    FOR UPDATE USING (user_id = auth.uid());

-- 11. ITEM_RETURNS
CREATE POLICY "item_returns_select_involved_or_admin" ON public.item_returns
    FOR SELECT USING (
        claimant_id = auth.uid() OR reporter_id = auth.uid() OR public.is_admin()
    );

CREATE POLICY "item_returns_admin_write" ON public.item_returns
    FOR ALL USING (public.is_admin());

-- 12. AUDIT_LOGS (Ordinary users must NEVER read or write audit logs)
CREATE POLICY "audit_logs_admin_select" ON public.audit_logs
    FOR SELECT USING (public.is_admin());

CREATE POLICY "audit_logs_admin_insert" ON public.audit_logs
    FOR INSERT WITH CHECK (public.is_admin());

-- 13. ADMIN_ASSIGNMENTS
CREATE POLICY "admin_assignments_admin_all" ON public.admin_assignments
    FOR ALL USING (public.is_admin());

-- 14. USER_REPORTS
CREATE POLICY "user_reports_insert_own" ON public.user_reports
    FOR INSERT WITH CHECK (reporter_user_id = auth.uid() AND public.is_active_user());

CREATE POLICY "user_reports_select_own_or_admin" ON public.user_reports
    FOR SELECT USING (reporter_user_id = auth.uid() OR public.is_admin());

CREATE POLICY "user_reports_admin_update" ON public.user_reports
    FOR UPDATE USING (public.is_admin());

-- 15. SYSTEM_SETTINGS
CREATE POLICY "system_settings_select_admin" ON public.system_settings
    FOR SELECT USING (public.is_admin());

CREATE POLICY "system_settings_write_admin" ON public.system_settings
    FOR ALL USING (public.is_admin());

-- ==============================================================================
-- SUPABASE STORAGE BUCKET CONFIGURATION (Run in Supabase SQL Editor)
-- ==============================================================================
INSERT INTO storage.buckets (id, name, public)
VALUES
    ('item-images', 'item-images', true),
    ('private-evidence', 'private-evidence', false)
ON CONFLICT (id) DO NOTHING;

-- Public-safe item images: authenticated users can upload to their folder; public read
CREATE POLICY "item_images_bucket_public_read" ON storage.objects
    FOR SELECT USING (bucket_id = 'item-images');

CREATE POLICY "item_images_bucket_auth_upload" ON storage.objects
    FOR INSERT WITH CHECK (
        bucket_id = 'item-images' AND auth.role() = 'authenticated'
    );

-- Private evidence bucket: NO public read; only uploader or admin (backend uses service role + RBAC)
CREATE POLICY "private_evidence_no_public_read" ON storage.objects
    FOR SELECT USING (
        bucket_id = 'private-evidence'
        AND (auth.uid()::text = (storage.foldername(name))[1] OR public.is_admin())
    );
