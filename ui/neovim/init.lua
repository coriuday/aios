-- ════════════════════════════════════════════════════════════════════════════
--  AIOS — Neovim Configuration
--  AI-first editor setup with local Ollama integration
-- ════════════════════════════════════════════════════════════════════════════

vim.g.mapleader      = " "
vim.g.maplocalleader = " "

-- ── Options ───────────────────────────────────────────────────────────────
local o = vim.opt
o.number         = true
o.relativenumber = true
o.tabstop        = 4
o.shiftwidth     = 4
o.expandtab      = true
o.smartindent    = true
o.wrap           = false
o.swapfile       = false
o.backup         = false
o.undofile       = true
o.hlsearch       = false
o.incsearch      = true
o.termguicolors  = true
o.scrolloff      = 8
o.signcolumn     = "yes"
o.cursorline     = true
o.splitbelow     = true
o.splitright     = true
o.clipboard      = "unnamedplus"
o.completeopt    = { "menuone", "noselect" }
o.pumheight      = 10
o.showmode       = false

-- ── Bootstrap lazy.nvim ───────────────────────────────────────────────────
local lazypath = vim.fn.stdpath("data") .. "/lazy/lazy.nvim"
if not vim.loop.fs_stat(lazypath) then
  vim.fn.system({
    "git", "clone", "--filter=blob:none",
    "https://github.com/folke/lazy.nvim.git",
    "--branch=stable", lazypath,
  })
end
vim.opt.rtp:prepend(lazypath)

-- ── Plugins ───────────────────────────────────────────────────────────────
require("lazy").setup({

  -- ── Theme ──────────────────────────────────────────────────────────────
  {
    "catppuccin/nvim",
    name     = "catppuccin",
    priority = 1000,
    config = function()
      require("catppuccin").setup({
        flavour  = "mocha",
        integrations = {
          treesitter   = true,
          telescope    = true,
          cmp          = true,
          gitsigns     = true,
          nvimtree     = true,
          lualine      = true,
        },
      })
      vim.cmd.colorscheme("catppuccin")
    end,
  },

  -- ── Status Line ────────────────────────────────────────────────────────
  {
    "nvim-lualine/lualine.nvim",
    opts = {
      options = {
        theme = "catppuccin",
        component_separators = { left = "", right = "" },
        section_separators   = { left = "", right = "" },
      },
      sections = {
        lualine_x = {
          "encoding", "fileformat", "filetype",
          {
            function() return " AI" end,
            color = { fg = "#00d4ff" },
          },
        },
      },
    },
  },

  -- ── File Explorer ──────────────────────────────────────────────────────
  {
    "nvim-tree/nvim-tree.lua",
    keys = { { "<leader>e", "<cmd>NvimTreeToggle<cr>", desc = "File explorer" } },
    opts = { view = { width = 30 } },
  },

  -- ── Fuzzy Finder ───────────────────────────────────────────────────────
  {
    "nvim-telescope/telescope.nvim",
    dependencies = { "nvim-lua/plenary.nvim" },
    keys = {
      { "<leader>ff", "<cmd>Telescope find_files<cr>",  desc = "Find files" },
      { "<leader>fg", "<cmd>Telescope live_grep<cr>",   desc = "Live grep"  },
      { "<leader>fb", "<cmd>Telescope buffers<cr>",     desc = "Buffers"    },
      { "<leader>fh", "<cmd>Telescope help_tags<cr>",   desc = "Help tags"  },
    },
  },

  -- ── Treesitter ─────────────────────────────────────────────────────────
  {
    "nvim-treesitter/nvim-treesitter",
    build = ":TSUpdate",
    config = function()
      require("nvim-treesitter.configs").setup({
        ensure_installed = {
          "bash", "python", "lua", "javascript", "typescript",
          "rust", "go", "c", "cpp", "json", "yaml", "toml", "markdown",
        },
        highlight    = { enable = true },
        indent       = { enable = true },
        auto_install = true,
      })
    end,
  },

  -- ── LSP ────────────────────────────────────────────────────────────────
  {
    "neovim/nvim-lspconfig",
    dependencies = {
      "williamboman/mason.nvim",
      "williamboman/mason-lspconfig.nvim",
      "hrsh7th/nvim-cmp",
      "hrsh7th/cmp-nvim-lsp",
      "hrsh7th/cmp-buffer",
      "hrsh7th/cmp-path",
      "L3MON4D3/LuaSnip",
      "saadparwaiz1/cmp_luasnip",
    },
    config = function()
      require("mason").setup()
      require("mason-lspconfig").setup({
        ensure_installed = { "pyright", "lua_ls", "bashls", "tsserver" },
        automatic_installation = true,
      })

      local lsp = require("lspconfig")
      local capabilities = require("cmp_nvim_lsp").default_capabilities()
      local on_attach = function(_, bufnr)
        local map = function(keys, func, desc)
          vim.keymap.set("n", keys, func, { buffer = bufnr, desc = "LSP: " .. desc })
        end
        map("gd",         vim.lsp.buf.definition,       "Go to definition")
        map("gr",         vim.lsp.buf.references,        "References")
        map("K",          vim.lsp.buf.hover,             "Hover docs")
        map("<leader>rn", vim.lsp.buf.rename,            "Rename")
        map("<leader>ca", vim.lsp.buf.code_action,       "Code action")
        map("<leader>f",  vim.lsp.buf.format,            "Format")
      end

      for _, server in ipairs({ "pyright", "lua_ls", "bashls" }) do
        lsp[server].setup({ capabilities = capabilities, on_attach = on_attach })
      end

      -- Completion
      local cmp = require("cmp")
      cmp.setup({
        snippet = {
          expand = function(args)
            require("luasnip").lsp_expand(args.body)
          end,
        },
        mapping = cmp.mapping.preset.insert({
          ["<C-b>"]     = cmp.mapping.scroll_docs(-4),
          ["<C-f>"]     = cmp.mapping.scroll_docs(4),
          ["<C-Space>"] = cmp.mapping.complete(),
          ["<CR>"]      = cmp.mapping.confirm({ select = true }),
          ["<Tab>"]     = cmp.mapping.select_next_item(),
          ["<S-Tab>"]   = cmp.mapping.select_prev_item(),
        }),
        sources = cmp.config.sources({
          { name = "nvim_lsp" },
          { name = "luasnip" },
          { name = "buffer" },
          { name = "path" },
        }),
      })
    end,
  },

  -- ── AI: Gen.nvim (Ollama integration) ─────────────────────────────────
  {
    "David-Kunz/gen.nvim",
    opts = {
      model   = "qwen2.5-coder:7b",
      host    = "localhost",
      port    = "11434",
      display_mode = "float",
      show_prompt  = false,
      show_model   = true,
      no_auto_close = false,
    },
    keys = {
      { "<leader>aa", ":Gen<cr>",                      mode = { "n", "v" }, desc = "AI menu" },
      { "<leader>ac", ":Gen Complete_Code<cr>",        mode = { "n", "v" }, desc = "Complete code" },
      { "<leader>ae", ":Gen Enhance_Code<cr>",         mode = { "n", "v" }, desc = "Enhance code" },
      { "<leader>as", ":Gen Summarize<cr>",            mode = { "n", "v" }, desc = "Summarize" },
      { "<leader>at", ":Gen Generate_Tests<cr>",       mode = { "n", "v" }, desc = "Generate tests" },
      { "<leader>af", ":Gen Fix_Code<cr>",             mode = { "n", "v" }, desc = "Fix code" },
      { "<leader>ad", ":Gen Add_Docstring<cr>",        mode = { "n", "v" }, desc = "Add docstring" },
    },
  },

  -- ── Git ────────────────────────────────────────────────────────────────
  {
    "lewis6991/gitsigns.nvim",
    opts = {
      current_line_blame = true,
      current_line_blame_opts = { delay = 500 },
    },
  },

  -- ── Comment ────────────────────────────────────────────────────────────
  { "numToStr/Comment.nvim", opts = {} },

  -- ── Auto pairs ─────────────────────────────────────────────────────────
  { "windwp/nvim-autopairs", event = "InsertEnter", opts = {} },

  -- ── Which-key ──────────────────────────────────────────────────────────
  {
    "folke/which-key.nvim",
    event = "VeryLazy",
    config = function()
      require("which-key").register({
        ["<leader>a"] = { name = "  AI" },
        ["<leader>f"] = { name = "  Find" },
        ["<leader>g"] = { name = "  Git" },
        ["<leader>l"] = { name = "  LSP" },
      })
    end,
  },

}, {
  ui = { border = "rounded" },
})

-- ── Extra Keymaps ─────────────────────────────────────────────────────────
local map = vim.keymap.set
map("n", "<Esc>",        "<cmd>nohlsearch<CR>")
map("n", "<leader>q",    vim.diagnostic.setloclist, { desc = "Diagnostics list" })
map("n", "[d",           vim.diagnostic.goto_prev,  { desc = "Prev diagnostic" })
map("n", "]d",           vim.diagnostic.goto_next,  { desc = "Next diagnostic" })
map("v", "<",            "<gv")
map("v", ">",            ">gv")
map("n", "<leader>w",    "<C-w>")
map("n", "<leader>+",    "<C-a>", { desc = "Increment" })
map("n", "<leader>-",    "<C-x>", { desc = "Decrement" })

-- Terminal
map("n", "<leader>tt", "<cmd>terminal<cr>", { desc = "Open terminal" })
map("t", "<Esc><Esc>",  "<C-\\><C-n>",    { desc = "Exit terminal" })
