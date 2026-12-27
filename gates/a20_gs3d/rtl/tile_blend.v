// Synthesizable 3D Gaussian Splatting (3DGS) 16-bit fixed-point tile alpha-blending PE (Q1.15 transmittance/color).
module tile_blend (
    input  wire        clk,
    input  wire        rst_n,
    input  wire        valid_in,
    input  wire        tile_clear,
    input  wire [15:0] alpha_q15,   // Gaussian opacity contribution in [0, 1) (Q1.15)
    input  wire [15:0] color_q15,   // Shaded RGB channel (Q1.15)
    output reg  [15:0] accum_q15,   // Accumulated pixel color (Q1.15)
    output reg  [15:0] trans_q15,   // Remaining transmittance T (Q1.15, starts at 0x7FFF)
    output reg         early_stop   // High when transmittance drops below threshold (~0.004)
);
    wire [31:0] weight_full = trans_q15 * alpha_q15;
    wire [15:0] weight_q15  = weight_full[30:15];
    wire [31:0] contrib     = weight_q15 * color_q15;
    wire [15:0] one_minus_a = 16'h7FFF - alpha_q15;
    wire [31:0] next_t_full = trans_q15 * one_minus_a;
    wire [15:0] next_t_q15  = next_t_full[30:15];
    wire [16:0] next_acc    = {1'b0, accum_q15} + {1'b0, contrib[30:15]};

    always @(posedge clk or negedge rst_n) begin
        if (!rst_n) begin
            accum_q15  <= 16'h0000;
            trans_q15  <= 16'h7FFF;
            early_stop <= 1'b0;
        end else if (tile_clear) begin
            accum_q15  <= 16'h0000;
            trans_q15  <= 16'h7FFF;
            early_stop <= 1'b0;
        end else if (valid_in && !early_stop) begin
            accum_q15  <= next_acc[16] ? 16'h7FFF : next_acc[15:0];
            trans_q15  <= next_t_q15;
            early_stop <= (next_t_q15 < 16'h0080);
        end
    end
endmodule
