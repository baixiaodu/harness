import { Injectable } from '@nestjs/common';
import { ConfigService } from '@nestjs/config';
import jwt, { SignOptions } from 'jsonwebtoken';

export interface JwtPayload {
  sub: number; // user id
  email: string;
  roleId?: number;
}

export interface JwtTokenResponse {
  accessToken: string;
  refreshToken?: string;
}

@Injectable()
export class JwtService {
  private readonly jwtSecret: string;
  private readonly expiresIn: string = '24h';

  constructor(private configService: ConfigService) {
    const secret = this.configService.get<string>('JWT_SECRET');
    if (!secret) {
      throw new Error('JWT_SECRET environment variable is required');
    }
    this.jwtSecret = secret;
  }

  /**
   * Sign a JWT token
   */
  sign(payload: JwtPayload): string {
    return jwt.sign(payload, this.jwtSecret, { expiresIn: this.expiresIn } as SignOptions);
  }

  /**
   * Verify a JWT token
   * @throws JsonWebTokenError if token is invalid
   * @throws TokenExpiredError if token has expired
   */
  verify(token: string): JwtPayload {
    const result = jwt.verify(token, this.jwtSecret);
    return result as unknown as JwtPayload;
  }

  /**
   * Refresh a JWT token
   * Returns a new token if the current one is still valid, throws otherwise
   */
  refresh(token: string): string {
    const payload = this.verify(token);
    // Create new token with same payload
    return this.sign({
      sub: payload.sub,
      email: payload.email,
      roleId: payload.roleId,
    });
  }
}
