-- ==============================================================================
-- CampusFind Seed Data (Categories & Default Policy Settings)
-- ==============================================================================

INSERT INTO public.categories (name, slug, icon, description) VALUES
    ('Electronics & Gadgets', 'electronics', 'laptop', 'Laptops, phones, earbuds, calculators, chargers, USB drives'),
    ('ID Cards & Keys', 'id-cards-keys', 'key-round', 'Student/staff ID cards, dorm keys, bike locks, access fobs'),
    ('Bags & Backpacks', 'bags-backpacks', 'backpack', 'Backpacks, laptop sleeves, totes, gym bags, pouches'),
    ('Books & Stationery', 'books-stationery', 'book-open', 'Textbooks, notebooks, lab manuals, pens, folders'),
    ('Wallets & Accessories', 'wallets-accessories', 'wallet', 'Wallets, watches, glasses, jewelry, water bottles'),
    ('Clothing & Gear', 'clothing-gear', 'shirt', 'Jackets, hoodies, umbrellas, sports equipment, helmets'),
    ('Documents & Lab Gear', 'documents-lab', 'file-text', 'Certificates, lab coats, safety goggles, project kits'),
    ('Other Items', 'other', 'package', 'Any other misplaced or found campus belongings')
ON CONFLICT (slug) DO NOTHING;

INSERT INTO public.system_settings (key, value, description) VALUES
    ('claim_response_timeout_hours', '24', 'Hours before an unanswered ownership request escalates to admin'),
    ('allowed_email_domains', 'college.edu,campus.edu', 'Comma-separated approved college email domains'),
    ('require_admin_approval_for_items', 'true', 'Require admin verification before new reports appear publicly')
ON CONFLICT (key) DO NOTHING;
