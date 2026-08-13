const express = require("express");
const dotenv = require("dotenv");

dotenv.config();

const app = express();

app.use(express.json());

// Serve frontend files from this folder
app.use(express.static(__dirname));

const HOSPILOT_BASE_URL = "https://hospilot.carer.ai";

// Login to Hospilot
app.post("/api/login", async (req, res) => {
    try {
        const response = await fetch(
            `${HOSPILOT_BASE_URL}/api/auth/login`,
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    username: process.env.HOSPILOT_USERNAME,
                    password: process.env.HOSPILOT_PASSWORD
                })
            }
        );

        const data = await response.json();

        if (!response.ok) {
            console.error("Hospilot login failed:", data);

            return res.status(response.status).json({
                error: "Hospilot login failed"
            });
        }

        res.json({
            success: true,
            token: data.token,
            user: data.user
        });

    } catch (error) {
        console.error("Login error:", error);

        res.status(500).json({
            error: "Unable to connect to Hospilot"
        });
    }
});

// Create a Hospilot planning session
app.post("/api/session", async (req, res) => {
    try {
        const { goal } = req.body;

        if (!goal || !goal.trim()) {
            return res.status(400).json({
                error: "Goal is required"
            });
        }

        // Login first to get a fresh token
        const loginResponse = await fetch(
            `${HOSPILOT_BASE_URL}/api/auth/login`,
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    username: process.env.HOSPILOT_USERNAME,
                    password: process.env.HOSPILOT_PASSWORD
                })
            }
        );

        const loginData = await loginResponse.json();

        if (!loginResponse.ok) {
            return res.status(loginResponse.status).json({
                error: "Hospilot login failed"
            });
        }

        const token = loginData.token;

        // Candidate prefix required by the assessment
        const candidateGoal = `[CANDIDATE-Anmol] ${goal.trim()}`;

        // Create session
        const sessionResponse = await fetch(
            `${HOSPILOT_BASE_URL}/api/sessions`,
            {
                method: "POST",
                headers: {
                    "Content-Type": "application/json",
                    "Authorization": `Bearer ${token}`
                },
                body: JSON.stringify({
                    goal: candidateGoal,
                    constraints: "",
                    autonomous: false
                })
            }
        );

        const sessionData = await sessionResponse.json();

        if (!sessionResponse.ok) {
            console.error("Session creation failed:", sessionData);

            return res.status(sessionResponse.status).json({
                error: "Failed to create Hospilot session"
            });
        }

        res.json({
            success: true,
            token,
            sessionId: sessionData.session_id,
            status: sessionData.status
        });

    } catch (error) {
        console.error("Session creation error:", error);

        res.status(500).json({
            error: "Unable to create Hospilot session"
        });
    }
});

// Poll a Hospilot session until its plan is ready
app.get("/api/session/:sessionId", async (req, res) => {
    try {
        const { sessionId } = req.params;
        const { token } = req.query;

        if (!sessionId || !token) {
            return res.status(400).json({
                error: "sessionId and token are required"
            });
        }

        const response = await fetch(
            `${HOSPILOT_BASE_URL}/api/sessions/${sessionId}`,
            {
                method: "GET",
                headers: {
                    "Authorization": `Bearer ${token}`
                }
            }
        );

        const data = await response.json();

        if (!response.ok) {
            console.error("Session polling failed:", data);

            return res.status(response.status).json({
                error: "Failed to fetch session"
            });
        }

        const pipeline = data.pipeline;

        res.json({
            success: true,
            sessionId,
            status: data.status,
            ready: Array.isArray(pipeline)
                ? pipeline.length > 0
                : Boolean(pipeline),
            pipeline: pipeline || null
        });

    } catch (error) {
        console.error("Polling error:", error);

        res.status(500).json({
            error: "Unable to fetch session"
        });
    }
});

const PORT = process.env.PORT || 3000;

app.listen(PORT, () => {
    console.log(`Server running at http://localhost:${PORT}`);
});